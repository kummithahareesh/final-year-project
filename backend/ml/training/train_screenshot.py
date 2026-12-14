"""Train DenseNet121 (transfer learning) on the prepared screenshot split.

  python -m ml.training.train_screenshot --data data/phish_iris --out artifacts/densenet121_v1 --epochs 25
Checkpoint + threshold are selected on VALIDATION only; the test split is scored once at the end.
"""

import argparse
import hashlib
import json
import random
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4
import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from ml.models.screenshot_densenet import (
    build_densenet121,
    freeze_backbone,
    train_tf,
    eval_tf,
    CLASS_NAMES,
    IMG_SIZE,
    MEAN,
    STD,
)
from ml.training.metrics import pick_threshold, report


class Shots(Dataset):
    def __init__(self, root, recs, tf):
        self.root, self.recs, self.tf = Path(root), recs, tf

    def __len__(self):
        return len(self.recs)

    def __getitem__(self, i):
        r = self.recs[i]
        with Image.open(self.root / "images" / r["file"]) as im:
            x = self.tf(im.convert("RGB"))
        return x, torch.tensor(float(r["label"]))


@torch.no_grad()
def predict(model, loader, dev):
    model.eval()
    ps, ys = [], []
    for x, y in loader:
        ps.append(torch.sigmoid(model(x.to(dev))).cpu().numpy())
        ys.append(y.numpy())
    return np.concatenate(ys), np.concatenate(ps)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=25)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--warmup_epochs", type=int, default=3)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--patience", type=int, default=6)
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    random.seed(a.seed)
    np.random.seed(a.seed)
    torch.manual_seed(a.seed)
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    recs = json.loads((Path(a.data) / "manifest.json").read_text())
    data_audit = json.loads((Path(a.data) / "audit_report.json").read_text())
    part = {s: [r for r in recs if r["split"] == s] for s in ("train", "val", "test")}
    # balanced sampling instead of loss re-weighting
    lab = np.array([r["label"] for r in part["train"]])
    cw = 1.0 / np.bincount(lab)
    sampler = WeightedRandomSampler(cw[lab], num_samples=len(lab), replacement=True)

    def mk(split, transform, **kwargs):
        return DataLoader(
            Shots(a.data, part[split], transform),
            batch_size=a.batch,
            num_workers=a.workers,
            **kwargs,
        )

    tr, va, te = mk("train", train_tf, sampler=sampler), mk("val", eval_tf), mk("test", eval_tf)

    model = build_densenet121(True).to(dev)
    crit = nn.BCEWithLogitsLoss()
    best, bad, out = {"f1": -1}, 0, Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    model_id = str(uuid4())
    log = []
    for ep in range(a.epochs):
        warm = ep < a.warmup_epochs
        freeze_backbone(model, warm)  # head-only warmup, then fine-tune everything
        opt = torch.optim.AdamW(
            [p for p in model.parameters() if p.requires_grad],
            lr=1e-3 if warm else 1e-4,
            weight_decay=1e-4,
        )
        model.train()
        tot = 0
        for x, y in tr:
            x, y = x.to(dev), y.to(dev)
            opt.zero_grad()
            loss = crit(model(x), y)
            loss.backward()
            opt.step()
            tot += loss.item() * len(y)
        yv, pv = predict(model, va, dev)
        t = pick_threshold(yv, pv)
        m = report(yv, pv, t)
        log.append(dict(epoch=ep, train_loss=tot / len(tr.dataset), val_f1=m["f1"], threshold=t))
        print(log[-1])
        if m["f1"] > best["f1"]:
            best, bad = dict(f1=m["f1"], threshold=t, epoch=ep), 0
            torch.save(model.state_dict(), out / "model.pt")  # safe state_dict only
        else:
            bad += 1
            if bad >= a.patience:
                break
    model.load_state_dict(torch.load(out / "model.pt", map_location=dev, weights_only=True))
    yv, pv = predict(model, va, dev)
    yt, pt = predict(model, te, dev)
    np.savez(out / "predictions.npz", y_val=yv, p_val=pv, y_test=yt, p_test=pt)
    manifest = dict(
        model_id=model_id,
        model_type="screenshot-densenet121",
        architecture="densenet121",
        pretrained="imagenet1k_v1",
        class_names=CLASS_NAMES,
        class_order=CLASS_NAMES,
        input_size=IMG_SIZE,
        mean=MEAN,
        std=STD,
        preprocessing="resize-224x224-rgb",
        preprocessing_version="rgb-imagenet-resize-v1",
        threshold=best["threshold"],
        best_epoch=best["epoch"],
        seed=a.seed,
        dataset="user-provided Phish-IRIS archive; archive citation/license not verified",
        dataset_id=hashlib.sha256((Path(a.data) / "manifest.json").read_bytes()).hexdigest(),
        source_archive=Path(data_audit["source"]).name,
        source_archive_sha256=data_audit.get("source_archive_sha256"),
        sample_count=data_audit["n_extracted"],
        status="candidate",
        created=datetime.now(timezone.utc).isoformat(),
        val_metrics=report(yv, pv, best["threshold"]),
        test_metrics=report(yt, pt, best["threshold"]),
        training_log=log,
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps(manifest["test_metrics"], indent=1))


if __name__ == "__main__":
    main()
