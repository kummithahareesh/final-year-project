"""Train the URL BiLSTM. Requires a CSV with columns: url,label (1=phishing) and optional 'domain'.
Domain-disjoint split; threshold chosen on validation only.
  python -m ml.training.train_url --csv urls.csv --out artifacts/bilstm_v1
"""

import argparse
import hashlib
import json
import random
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset
from ml.models.url_bilstm import URLBiLSTM
from ml.models.url_encoding import encode_url, ENCODING_VERSION, MAX_LEN
from ml.training.metrics import pick_threshold, report
from app.services.domains import registered_domain


def domain_split(df, seed, frac=(0.7, 0.15)):
    doms = df["domain"].unique().tolist()
    random.Random(seed).shuffle(doms)
    a, b = int(len(doms) * frac[0]), int(len(doms) * (frac[0] + frac[1]))

    def pick(domains):
        return df[df["domain"].isin(set(domains))]

    return pick(doms[:a]), pick(doms[a:b]), pick(doms[b:])


class URLs(Dataset):
    def __init__(self, frame):
        self.urls = frame["url"].astype(str).tolist()
        self.labels = frame["label"].astype(float).tolist()

    def __len__(self):
        return len(self.urls)

    def __getitem__(self, index):
        return torch.tensor(encode_url(self.urls[index]), dtype=torch.long), torch.tensor(
            self.labels[index]
        )


def loader(df, bs, shuffle, seed):
    generator = torch.Generator().manual_seed(seed)
    return DataLoader(URLs(df), batch_size=bs, shuffle=shuffle, generator=generator, num_workers=0)


@torch.no_grad()
def predict(m, dl, dev):
    m.eval()
    ps, ys = [], []
    for x, y in dl:
        ps.append(torch.sigmoid(m(x.to(dev))).cpu().numpy())
        ys.append(y.numpy())
    return np.concatenate(ys), np.concatenate(ps)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--progress-every", type=int, default=25)
    a = ap.parse_args()
    random.seed(a.seed)
    np.random.seed(a.seed)
    torch.manual_seed(a.seed)
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    df = pd.read_csv(a.csv).dropna(subset=["url", "label"]).copy()
    df["url"] = df["url"].astype(str)
    df["label"] = pd.to_numeric(df["label"], errors="raise").astype(int)
    if not set(df["label"].unique()) <= {0, 1}:
        raise ValueError("Labels must be explicitly mapped to 0=legitimate and 1=phishing")
    if "domain" not in df:
        df["domain"] = df["url"].map(registered_domain)
    if {"train", "val", "test"} <= set(df.get("split", [])):
        parts = tuple(df[df["split"] == split] for split in ("train", "val", "test"))
        if any(part.empty for part in parts):
            raise ValueError("Prepared split is missing a partition")
        if any(part["label"].nunique() < 2 for part in parts):
            raise ValueError("Every domain-disjoint partition must contain both classes")
        if any(
            set(parts[i]["domain"]) & set(parts[j]["domain"])
            for i in range(3)
            for j in range(i + 1, 3)
        ):
            raise ValueError("Registered domains overlap across prepared partitions")
        tr_df, va_df, te_df = parts
        split_description = "prepared registered-domain-disjoint 70/15/15"
    else:
        tr_df, va_df, te_df = domain_split(df, a.seed)
        if any(part["label"].nunique() < 2 for part in (tr_df, va_df, te_df)):
            raise ValueError("Domain split must place both classes in train, validation, and test")
        split_description = "registered-domain-disjoint 70/15/15"
    tr, va, te = (
        loader(tr_df, a.batch, True, a.seed),
        loader(va_df, a.batch, False, a.seed),
        loader(te_df, a.batch, False, a.seed),
    )
    m = URLBiLSTM().to(dev)
    opt = torch.optim.AdamW(m.parameters(), 1e-3, weight_decay=1e-4)
    positive = int(tr_df["label"].sum())
    negative = int(len(tr_df) - positive)
    crit = nn.BCEWithLogitsLoss(pos_weight=torch.tensor([negative / max(1, positive)], device=dev))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    best = {"f1": -1}
    model_id = str(uuid4())
    for ep in range(a.epochs):
        m.train()
        running_loss = 0.0
        window_batches = 0
        for batch_index, (x, y) in enumerate(tr, start=1):
            x, y = x.to(dev), y.to(dev)
            opt.zero_grad()
            loss = crit(m(x), y)
            loss.backward()
            opt.step()
            running_loss += loss.item()
            window_batches += 1
            if batch_index % a.progress_every == 0 or batch_index == len(tr):
                print(
                    dict(
                        stage="training",
                        epoch=ep + 1,
                        batch=batch_index,
                        batches=len(tr),
                        mean_loss=running_loss / window_batches,
                        device=str(dev),
                    ),
                    flush=True,
                )
                running_loss = 0.0
                window_batches = 0
        yv, pv = predict(m, va, dev)
        t = pick_threshold(yv, pv)
        f = report(yv, pv, t)["f1"]
        print(
            dict(epoch=ep + 1, epochs=a.epochs, val_f1=f, threshold=t, device=str(dev)), flush=True
        )
        if f > best["f1"]:
            best = dict(f1=f, threshold=t, epoch=ep)
            torch.save(m.state_dict(), out / "model.pt")
    m.load_state_dict(torch.load(out / "model.pt", map_location=dev, weights_only=True))
    yt, pt = predict(m, te, dev)
    yv, pv = predict(m, va, dev)
    np.savez(out / "predictions.npz", y_val=yv, p_val=pv, y_test=yt, p_test=pt)
    dataset_sha256 = hashlib.sha256(Path(a.csv).read_bytes()).hexdigest()
    manifest = dict(
        model_id=model_id,
        model_type="url-bilstm",
        architecture="bilstm-2x128-bytes",
        encoding_version=ENCODING_VERSION,
        max_len=MAX_LEN,
        threshold=best["threshold"],
        seed=a.seed,
        status="candidate",
        split=split_description,
        dataset_id=dataset_sha256,
        dataset_sha256=dataset_sha256,
        dataset_source=Path(a.csv).name,
        created=datetime.now(timezone.utc).isoformat(),
        train_sample_count=len(tr_df),
        val_sample_count=len(va_df),
        test_sample_count=len(te_df),
        val_metrics=report(yv, pv, best["threshold"]),
        test_metrics=report(yt, pt, best["threshold"]),
        class_distribution={
            "train": tr_df["label"].value_counts().to_dict(),
            "validation": va_df["label"].value_counts().to_dict(),
            "test": te_df["label"].value_counts().to_dict(),
        },
        torch_version=torch.__version__,
        numpy_version=np.__version__,
        pandas_version=pd.__version__,
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
