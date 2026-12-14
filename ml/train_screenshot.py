# ruff: noqa: E402
"""Safely prepare the supplied screenshot ZIP and train a DenseNet121 candidate.

Run from the repository root with the project venv:
  .venv/Scripts/python.exe ml/train_screenshot.py "C:/path/archive.zip"

This offline training command never executes or opens any URL from the archive.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import re
import sys
import stat
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import numpy as np
import pandas as pd
import timm
import torch
from PIL import Image, ImageOps
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit
from torch import nn
from torch.utils.data import DataLoader, Dataset, TensorDataset
from torchvision.transforms import ColorJitter, RandomAffine

from app.db import connect
from app.services.domains import registered_domain
from app.settings import get_settings

LABEL_DIRS = {"genuine_site_0": 0, "phishing_site_1": 1}
PHISH_IRIS_CATEGORIES = {
    "adobe",
    "alibaba",
    "amazon",
    "apple",
    "boa",
    "chase",
    "dhl",
    "dropbox",
    "facebook",
    "linkedin",
    "microsoft",
    "paypal",
    "wellsfargo",
    "yahoo",
    "other",
}
MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024
MAX_UNPACKED_BYTES = 1024 * 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGES = 10_000
INPUT_SIZE = 224
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
PAD_RGB = tuple(round(x * 255) for x in MEAN)
SUFFIX_EXTRACTOR = None
SUFFIX_PATTERN = None


def _site_group(filename: str) -> str:
    """Recover a registered domain from the archive's URL-derived filename."""
    global SUFFIX_EXTRACTOR, SUFFIX_PATTERN
    import tldextract

    if SUFFIX_EXTRACTOR is None:
        SUFFIX_EXTRACTOR = tldextract.TLDExtract(suffix_list_urls=())
        suffixes = sorted(
            (
                suffix
                for suffix in SUFFIX_EXTRACTOR.tlds
                if not suffix.startswith(("!", "*."))
            ),
            key=len,
            reverse=True,
        )
        SUFFIX_PATTERN = re.compile(
            r"\.((?:" + "|".join(re.escape(x) for x in suffixes) + r"))", re.I
        )
    name = PurePosixPath(filename).stem
    name = re.sub(r"^(?:genuine_|phishing_)", "", name, flags=re.IGNORECASE)
    ip_match = re.match(r"^(\d{1,3}(?:\.\d{1,3}){3})", name)
    if ip_match:
        return "ip:" + ip_match.group(1)
    matches = list(SUFFIX_PATTERN.finditer(name))
    if matches:
        # These names concatenate the host and path; the final PSL suffix before
        # the encoded path is the best available host boundary.
        host = name[: matches[-1].end()]
        domain = registered_domain("https://" + host)
        if domain and "." in domain:
            return domain
    return "unparsed:" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]


def prepare_archive(archive_path: Path, output_dir: Path) -> tuple[pd.DataFrame, dict]:
    if not archive_path.is_file() or archive_path.suffix.lower() != ".zip":
        raise ValueError("Provide a local .zip screenshot dataset")
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("Archive exceeds the 1 GB compressed size limit")
    output_dir.mkdir(parents=True, exist_ok=True)
    with archive_path.open("rb") as source:
        archive_hash = hashlib.file_digest(source, "sha256").hexdigest()
    groups_by_hash: dict[str, dict] = {}
    conflicts: set[str] = set()
    class_counts = Counter()
    total_unpacked = 0
    grouping_protocol = "registered-domain groups inferred from URL-derived filenames"
    domain_identifiers_available = True

    with zipfile.ZipFile(archive_path) as archive:
        entries = [item for item in archive.infolist() if not item.is_dir()]
        if len(entries) > MAX_IMAGES:
            raise ValueError("Archive contains too many files")
        for item in entries:
            member = PurePosixPath(item.filename)
            if member.is_absolute() or ".." in member.parts or "\\" in item.filename:
                raise ValueError("Archive contains an unsafe path")
            unix_mode = item.external_attr >> 16
            if unix_mode and stat.S_IFMT(unix_mode) not in {0, stat.S_IFREG}:
                raise ValueError("Archive contains a non-regular file")
            root = member.parts[0].lower() if member.parts else ""
            if root in {"phish-irish", "phish-iris"}:
                if len(member.parts) == 2 and member.name.lower() == "readme.txt":
                    if item.file_size > 64 * 1024:
                        raise ValueError("Dataset readme is unexpectedly large")
                    continue
                if (
                    len(member.parts) != 3
                    or member.parts[1].lower() not in PHISH_IRIS_CATEGORIES
                ):
                    raise ValueError(
                        "Expected Phish-IRIS <brand-or-other>/<image> folders"
                    )
                category = member.parts[1].lower()
                label = 0 if category == "other" else 1
                if member.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                    raise ValueError(
                        "Phish-IRIS folders may contain supported images only"
                    )
                family = re.sub(r"\s+", " ", member.stem.casefold()).strip()
                site_group = f"phish-iris:{category}:{family}"
                grouping_protocol = "exact-image de-duplication and source-category/filename-family grouping; source domains are not supplied"
                domain_identifiers_available = False
            elif root == "screenshots":
                if len(member.parts) < 3:
                    raise ValueError("Expected screenshots/<class>/<image>.png layout")
                label = LABEL_DIRS.get(member.parts[1].lower())
                if label is None or member.suffix.lower() != ".png":
                    raise ValueError(
                        "Only genuine_site_0 and phishing_site_1 PNG folders are supported"
                    )
                site_group = _site_group(item.filename)
            else:
                raise ValueError(
                    "Expected screenshots/<class>/... or Phish-IRIS/<brand-or-other>/... layout"
                )
            if item.file_size <= 0 or item.file_size > MAX_IMAGE_BYTES:
                raise ValueError("An image is empty or exceeds the 20 MB limit")
            total_unpacked += item.file_size
            if total_unpacked > MAX_UNPACKED_BYTES:
                raise ValueError("Archive expands beyond the 1 GB limit")
            payload = archive.read(item)
            digest = hashlib.sha256(payload).hexdigest()
            class_counts[label] += 1
            try:
                with Image.open(io.BytesIO(payload)) as image:
                    actual_format = image.format
                    if (
                        actual_format not in {"PNG", "JPEG", "WEBP"}
                        or image.width < 96
                        or image.height < 96
                    ):
                        raise ValueError(
                            "Image must be a supported, decodable image at least 96x96"
                        )
                    if (
                        image.width > 8192
                        or image.height > 8192
                        or image.width * image.height > 40_000_000
                    ):
                        raise ValueError(
                            "Image dimensions exceed safe processing limits"
                        )
                    image.verify()
            except Exception as exc:
                raise ValueError(f"Invalid screenshot image: {item.filename}") from exc
            prior = groups_by_hash.get(digest)
            if prior:
                if prior["label"] != label:
                    conflicts.add(digest)
                continue
            groups_by_hash[digest] = {
                "sha256": digest,
                "label": label,
                "path": None,
                "archive_path": str(archive_path.resolve()),
                "archive_member": item.filename,
                "filename": item.filename,
                "site_group": site_group,
            }

    records = [
        {
            "path": row["path"],
            "archive_path": row["archive_path"],
            "archive_member": row["archive_member"],
            "label": row["label"],
            "site_group": row["site_group"],
            "sha256": digest,
            "source_member": row["filename"],
        }
        for digest, row in groups_by_hash.items()
        if digest not in conflicts
    ]
    duplicate_count = sum(class_counts.values()) - len(groups_by_hash)
    frame = pd.DataFrame(records)
    if frame.empty or frame["label"].nunique() != 2:
        raise ValueError(
            "After duplicate/conflict removal both label classes must remain"
        )
    report = {
        "source_archive_sha256": archive_hash,
        "archive_members": len(entries),
        "file_count": len(frame),
        "source_class_counts": {
            "legitimate": class_counts[0],
            "phishing": class_counts[1],
        },
        "unique_images_before_conflict_removal": len(groups_by_hash),
        "exact_duplicate_files_removed": duplicate_count,
        "cross_label_duplicate_images_removed": len(conflicts),
        "training_images": len(frame),
        "class_distribution": {
            "legitimate": int((frame.label == 0).sum()),
            "phishing": int((frame.label == 1).sum()),
        },
        "registered_site_groups": int(frame.site_group.nunique())
        if domain_identifiers_available
        else None,
        "source_group_count": int(frame.site_group.nunique()),
        "class_site_group_counts": {
            "legitimate": int(frame[frame.label == 0].site_group.nunique()),
            "phishing": int(frame[frame.label == 1].site_group.nunique()),
        }
        if domain_identifiers_available
        else None,
        "class_source_group_counts": {
            "legitimate": int(frame[frame.label == 0].site_group.nunique()),
            "phishing": int(frame[frame.label == 1].site_group.nunique()),
        },
        "cross_class_site_groups": int(
            sum(
                bool(set(group.label) == {0, 1})
                for _, group in frame.groupby("site_group")
            )
        ),
        "grouping_protocol": grouping_protocol,
        "domain_identifiers_available": domain_identifiers_available,
        "license": "not supplied in archive; confirm dataset usage rights before redistribution",
    }
    frame.to_csv(output_dir / "dataset_manifest.csv", index=False)
    (output_dir / "dataset_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return frame, report


def grouped_holdout(frame: pd.DataFrame, test_fraction: float, seed: int):
    y = frame.label.to_numpy()
    groups = frame.site_group.to_numpy()
    overall_ratio = float(y.mean())
    best = None
    splitter = GroupShuffleSplit(
        n_splits=120, test_size=test_fraction, random_state=seed
    )
    for train_idx, holdout_idx in splitter.split(frame, y, groups):
        if len(set(y[train_idx])) != 2 or len(set(y[holdout_idx])) != 2:
            continue
        size_error = abs(len(holdout_idx) / len(frame) - test_fraction)
        class_error = abs(float(y[holdout_idx].mean()) - overall_ratio)
        score = size_error + 1.5 * class_error
        if best is None or score < best[0]:
            best = (score, train_idx, holdout_idx)
    if best is None:
        raise ValueError(
            "Could not create two-class site-disjoint groups; dataset needs more labeled sites"
        )
    return best[1], best[2]


class ScreenshotDataset(Dataset):
    def __init__(self, frame: pd.DataFrame, training: bool):
        self.frame = frame.reset_index(drop=True)
        self.training = training
        self.color = ColorJitter(brightness=0.08, contrast=0.08) if training else None
        self.geometry = (
            RandomAffine(
                degrees=0, translate=(0.01, 0.01), scale=(0.97, 1.02), fill=PAD_RGB
            )
            if training
            else None
        )
        archive_paths = (
            self.frame.get("archive_path", pd.Series(dtype=str)).dropna().unique()
        )
        self.archive = zipfile.ZipFile(archive_paths[0]) if len(archive_paths) else None

    def __len__(self):
        return len(self.frame)

    def __getitem__(self, index):
        row = self.frame.iloc[index]
        if self.archive is not None and pd.notna(row.get("archive_member")):
            with (
                self.archive.open(row.archive_member) as source_file,
                Image.open(source_file) as source,
            ):
                image = source.convert("RGB")
        else:
            with Image.open(row.path) as source:
                image = source.convert("RGB")
        image = ImageOps.contain(
            image, (INPUT_SIZE, INPUT_SIZE), method=Image.Resampling.BILINEAR
        )
        canvas = Image.new("RGB", (INPUT_SIZE, INPUT_SIZE), PAD_RGB)
        canvas.paste(
            image, ((INPUT_SIZE - image.width) // 2, (INPUT_SIZE - image.height) // 2)
        )
        if self.training:
            canvas = self.color(canvas)
            canvas = self.geometry(canvas)
        pixels = np.asarray(canvas, dtype=np.float32) / 255.0
        tensor = torch.from_numpy(pixels).permute(2, 0, 1)
        mean = torch.tensor(MEAN, dtype=tensor.dtype).view(3, 1, 1)
        std = torch.tensor(STD, dtype=tensor.dtype).view(3, 1, 1)
        return (tensor - mean) / std, torch.tensor(
            float(row.label), dtype=torch.float32
        )


def metrics_for(y_true, probabilities, threshold):
    predicted = probabilities >= threshold
    return {
        "accuracy": float(accuracy_score(y_true, predicted)),
        "precision": float(precision_score(y_true, predicted, zero_division=0)),
        "recall": float(recall_score(y_true, predicted, zero_division=0)),
        "f1": float(f1_score(y_true, predicted, zero_division=0)),
        "roc_auc": float(roc_auc_score(y_true, probabilities)),
        "confusion_matrix": confusion_matrix(y_true, predicted, labels=[0, 1]).tolist(),
        "test_sample_count": int(len(y_true)),
        "class_distribution": {
            "legitimate": int((np.asarray(y_true) == 0).sum()),
            "phishing": int((np.asarray(y_true) == 1).sum()),
        },
    }


def train(
    archive_path: Path,
    epochs: int,
    batch_size: int,
    seed: int,
    dataset_id: str | None = None,
):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(min(4, torch.get_num_threads()))
    settings = get_settings()
    with archive_path.open("rb") as source:
        requested_archive_hash = hashlib.file_digest(source, "sha256").hexdigest()
    scratch = (
        settings.data_dir
        / "training-source"
        / "screenshots"
        / f"archive-{requested_archive_hash[:12]}"
    )
    frame, data_report = prepare_archive(archive_path, scratch)
    trainval_idx, test_idx = grouped_holdout(frame, 0.20, seed)
    remaining = frame.iloc[trainval_idx].reset_index(drop=True)
    train_rel, val_rel = grouped_holdout(remaining, 0.20, seed + 1)
    train_frame = remaining.iloc[train_rel].reset_index(drop=True)
    val_frame = remaining.iloc[val_rel].reset_index(drop=True)
    test_frame = frame.iloc[test_idx].reset_index(drop=True)
    if len(set(test_frame.site_group) & set(train_frame.site_group)) or len(
        set(test_frame.site_group) & set(val_frame.site_group)
    ):
        raise RuntimeError("Site group leakage detected in split")

    model_id = str(uuid4())
    client, db = connect(settings.mongodb_uri, settings.mongodb_database)
    admin = db.users.find_one(
        {"email_normalized": settings.admin_email.strip().casefold()}
    )
    if not admin or admin.get("role") != "admin":
        client.close()
        raise PermissionError(
            "An existing administrator account is required to register a model candidate"
        )
    owner_id = str(admin["_id"])
    dataset_record = None
    if dataset_id:
        dataset_record = db.datasets.find_one(
            {
                "_id": dataset_id,
                "owner_id": owner_id,
                "dataset_type": "screenshot",
                "validation_status": "approved",
            }
        )
        if (
            not dataset_record
            or dataset_record.get("source_archive_sha256")
            != data_report["source_archive_sha256"]
        ):
            client.close()
            raise ValueError(
                "The selected approved screenshot dataset does not match this archive"
            )
    else:
        dataset_id = str(uuid4())
    job = {
        "_id": model_id,
        "job_type": "screenshot-densenet121",
        "status": "running",
        "progress": 0.0,
        "owner_id": owner_id,
        "dataset_id": dataset_id,
        "config": {
            "architecture": "DenseNet121",
            "epochs": epochs,
            "batch_size": batch_size,
            "random_seed": seed,
        },
        "logs": [],
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    if not dataset_record:
        db.datasets.insert_one(
            {
                "_id": dataset_id,
                "name": "Uploaded screenshot archive",
                "dataset_type": "screenshot",
                "owner_id": owner_id,
                "source": "user-provided ZIP; provenance/license not included in archive",
                "source_archive_sha256": data_report["source_archive_sha256"],
                "storage_ref": str(archive_path.resolve()),
                "manifest_ref": str((scratch / "dataset_manifest.csv").resolve()),
                "validation_status": "approved",
                "sample_count": data_report["training_images"],
                "class_distribution": data_report["class_distribution"],
                "validation": data_report,
                "created_at": datetime.now(timezone.utc),
                "retention": "local training dataset; remove via documented retention policy",
            }
        )
    candidate = ROOT / "artifacts" / "candidates" / model_id
    candidate.mkdir(parents=True, exist_ok=False)
    db.training_jobs.insert_one(job)

    def log(message, progress):
        now = datetime.now(timezone.utc)
        print(message, flush=True)
        db.training_jobs.update_one(
            {"_id": model_id},
            {
                "$set": {"progress": progress, "updated_at": now},
                "$push": {"logs": {"at": now, "message": message}},
            },
        )

    try:
        feature_batch_size = min(16, batch_size * 2)
        log(
            f"Prepared {len(frame)} unique, non-conflicting images; split by {data_report['grouping_protocol']} into train={len(train_frame)}, validation={len(val_frame)}, test={len(test_frame)}.",
            0.05,
        )
        model = timm.create_model("densenet121", pretrained=True, num_classes=2)
        # Linear-probe transfer learning is practical for this small dataset on a
        # CPU: compute ImageNet DenseNet features once, then fit the binary head.
        for parameter in model.parameters():
            parameter.requires_grad = False
        model.eval()

        def embeddings(
            partition: pd.DataFrame, training_augmentation: bool, progress_start: float
        ):
            loader = DataLoader(
                ScreenshotDataset(partition, training_augmentation),
                batch_size=feature_batch_size,
                shuffle=False,
                num_workers=0,
            )
            features, labels = [], []
            with torch.inference_mode():
                for batch_index, (images, targets) in enumerate(loader):
                    vector = model.forward_head(
                        model.forward_features(images), pre_logits=True
                    )
                    features.append(vector.cpu())
                    labels.append(targets.to(torch.int64).cpu())
                    progress = progress_start + 0.1 * (batch_index + 1) / max(
                        1, len(loader)
                    )
                    if (batch_index + 1) % 10 == 0 or batch_index + 1 == len(loader):
                        log(
                            f"Extracting DenseNet features: {batch_index + 1}/{len(loader)} batches.",
                            progress,
                        )
            return torch.cat(features), torch.cat(labels)

        cache_path = (
            scratch
            / f"features_{data_report['source_archive_sha256'][:12]}_seed{seed}_224.pt"
        )
        if cache_path.is_file():
            cached = torch.load(cache_path, map_location="cpu", weights_only=True)
            train_x, train_y = cached["train_x"], cached["train_y"]
            val_x, val_y = cached["val_x"], cached["val_y"]
            test_x, test_y = cached["test_x"], cached["test_y"]
            log(
                "Loaded locally cached DenseNet features for this archive and split seed.",
                0.44,
            )
        else:
            log(
                "Loaded pretrained DenseNet121; extracting fixed ImageNet visual features.",
                0.06,
            )
            train_x, train_y = embeddings(train_frame, False, 0.07)
            augmented_x, augmented_y = embeddings(train_frame, True, 0.18)
            train_x = torch.cat((train_x, augmented_x), dim=0)
            train_y = torch.cat((train_y, augmented_y), dim=0)
            val_x, val_y = embeddings(val_frame, False, 0.29)
            test_x, test_y = embeddings(test_frame, False, 0.40)
            torch.save(
                {
                    "train_x": train_x,
                    "train_y": train_y,
                    "val_x": val_x,
                    "val_y": val_y,
                    "test_x": test_x,
                    "test_y": test_y,
                },
                cache_path,
            )
        hidden_size = 256
        head = nn.Sequential(
            nn.Linear(model.num_features, hidden_size),
            nn.ReLU(inplace=True),
            nn.Dropout(p=0.35),
            nn.Linear(hidden_size, 2),
        )
        counts = np.bincount(train_frame.label.to_numpy(), minlength=2)
        class_weights = torch.tensor(
            [len(train_frame) / (2 * max(1, int(count))) for count in counts],
            dtype=torch.float32,
        )
        criterion = nn.CrossEntropyLoss(weight=class_weights)
        optimizer = torch.optim.AdamW(head.parameters(), lr=0.001, weight_decay=1e-3)
        feature_loader = DataLoader(
            TensorDataset(train_x, train_y), batch_size=128, shuffle=True
        )
        best_head = None
        best_val_f1 = -1.0
        best_val_loss = float("inf")
        best_threshold = 0.5
        patience = 6
        stale = 0

        def score_head(x, y):
            head.eval()
            with torch.inference_mode():
                logits = head(x)
                loss = float(criterion(logits, y))
                scores = torch.softmax(logits, dim=1)[:, 1].cpu().numpy()
            return loss, y.cpu().numpy(), scores

        for epoch in range(1, epochs + 1):
            head.train()
            losses = []
            for features_batch, labels_batch in feature_loader:
                logits = head(features_batch)
                loss = criterion(logits, labels_batch)
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                optimizer.step()
                losses.append(float(loss.detach()))
            train_loss = float(np.mean(losses))
            val_loss, val_y_np, val_scores = score_head(val_x, val_y)
            thresholds = [i / 100 for i in range(20, 81)]
            epoch_threshold = max(
                thresholds,
                key=lambda threshold: f1_score(
                    val_y_np, val_scores >= threshold, zero_division=0
                ),
            )
            val_f1 = f1_score(val_y_np, val_scores >= epoch_threshold, zero_division=0)
            log(
                f"Epoch {epoch}/{epochs}: train_loss={train_loss:.4f}, validation_loss={val_loss:.4f}, validation_f1={val_f1:.4f}, validation_threshold={epoch_threshold:.2f}.",
                0.08 + 0.82 * epoch / epochs,
            )
            if val_f1 > best_val_f1 or (
                val_f1 == best_val_f1 and val_loss < best_val_loss
            ):
                best_val_f1, best_val_loss, best_threshold = (
                    float(val_f1),
                    val_loss,
                    float(epoch_threshold),
                )
                best_head = {
                    key: value.detach().cpu().clone()
                    for key, value in head.state_dict().items()
                }
                stale = 0
            else:
                stale += 1
                if stale >= patience:
                    log("Early stopping after validation F1 did not improve.", 0.92)
                    break
        if best_head is None:
            raise RuntimeError("Training did not produce a usable checkpoint")
        head.load_state_dict(best_head, strict=True)
        model.classifier = head
        model.eval()
        test_loss, test_y_np, test_probabilities = score_head(test_x, test_y)
        test_metrics = metrics_for(test_y_np, test_probabilities, best_threshold)
        test_metrics["test_loss"] = test_loss
        test_metrics["validation_f1_at_selected_threshold"] = best_val_f1
        test_metrics["validation_threshold"] = best_threshold
        test_metrics["test_threshold_is_validation_selected"] = True
        torch.save(model.state_dict(), candidate / "model.pt")
        manifest = {
            "model_id": model_id,
            "model_type": "screenshot-densenet121",
            "architecture": "timm/densenet121",
            "class_order": ["legitimate", "phishing"],
            "input_size": INPUT_SIZE,
            "preprocessing_version": "rgb-letterbox-imagenet-v1",
            "classifier_hidden_size": hidden_size,
            "threshold": best_threshold,
            "pretrained_source": "timm/timm-densenet121.ra_in1k",
            "training_strategy": "frozen_imagenet_backbone_linear_probe_with_light_augmentation",
            "dataset_id": dataset_id,
            "dataset_sha256": data_report["source_archive_sha256"],
            "random_seed": seed,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "torch_version": torch.__version__,
            "timm_version": timm.__version__,
        }
        (candidate / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        split_report = {
            "train": len(train_frame),
            "validation": len(val_frame),
            "test": len(test_frame),
            "group_disjoint": True,
            "domain_disjoint": data_report["domain_identifiers_available"],
            "grouping_protocol": data_report["grouping_protocol"],
        }
        (candidate / "metrics.json").write_text(
            json.dumps(
                {"metrics": test_metrics, "data": data_report, "split": split_report},
                indent=2,
            ),
            encoding="utf-8",
        )
        registry_record = {
            "_id": model_id,
            "model_type": "screenshot-densenet121",
            "status": "candidate" if test_metrics["f1"] >= 0.70 else "rejected",
            "artifact_ref": str(candidate.resolve()),
            "dataset_id": dataset_id,
            "dataset_version": 1,
            "training_job_id": model_id,
            "preprocessing_version": manifest["preprocessing_version"],
            "threshold": best_threshold,
            "metrics": test_metrics,
            "created_at": datetime.now(timezone.utc),
        }
        db.model_registry.insert_one(registry_record)
        db.model_metrics.insert_one(
            {
                "_id": model_id,
                "model_version_id": model_id,
                **test_metrics,
                "created_at": datetime.now(timezone.utc),
            }
        )
        db.training_jobs.update_one(
            {"_id": model_id},
            {
                "$set": {
                    "status": "completed",
                    "progress": 1.0,
                    "metrics": test_metrics,
                    "model_version_id": model_id,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )
        db.audit_logs.insert_one(
            {
                "actor_id": owner_id,
                "action": "model.screenshot_candidate.created"
                if test_metrics["f1"] >= 0.70
                else "model.screenshot_candidate.rejected",
                "target_id": model_id,
                "created_at": datetime.now(timezone.utc),
                "metadata": {
                    "dataset_id": dataset_id,
                    "f1": test_metrics["f1"],
                    "reason": None
                    if test_metrics["f1"] >= 0.70
                    else "Held-out F1 below the configured 0.70 acceptance threshold",
                },
            }
        )
        report = {
            "model_id": model_id,
            "candidate": str(candidate),
            "dataset_id": dataset_id,
            "dataset_report": data_report,
            "split": split_report,
            "metrics": test_metrics,
        }
        print(json.dumps(report, indent=2), flush=True)
        return report
    except Exception as exc:
        db.training_jobs.update_one(
            {"_id": model_id},
            {
                "$set": {
                    "status": "failed",
                    "failure_code": type(exc).__name__,
                    "updated_at": datetime.now(timezone.utc),
                },
                "$push": {
                    "logs": {
                        "at": datetime.now(timezone.utc),
                        "message": "Screenshot training failed; details kept in local console.",
                    }
                },
            },
        )
        raise
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--dataset-id", help="Use an existing approved screenshot dataset record"
    )
    args = parser.parse_args()
    if not 4 <= args.epochs <= 40 or not 2 <= args.batch_size <= 32:
        parser.error("--epochs must be 4..40 and --batch-size must be 2..32")
    train(
        args.archive.expanduser().resolve(),
        args.epochs,
        args.batch_size,
        args.seed,
        args.dataset_id,
    )


if __name__ == "__main__":
    main()
