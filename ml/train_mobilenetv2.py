# ruff: noqa: E402
"""Train and evaluate a MobileNetV2 screenshot classifier from the validated ZIP.

Uses pretrained timm MobileNetV2 visual features and a Keras-snippet-style
Dropout/sigmoid classification head. The PyTorch implementation keeps the
project's installed ML stack while preserving transfer learning and evaluation.
"""

from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import numpy as np
import pandas as pd
import timm
import torch
from PIL import Image, ImageOps
from sklearn.metrics import f1_score
from torch import nn
from torch.utils.data import DataLoader, Dataset, TensorDataset
from torchvision.transforms import ColorJitter, RandomAffine

from app.db import connect
from app.settings import get_settings
from train_screenshot import grouped_holdout, metrics_for, prepare_archive

IMG_SIZE = 224
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
PAD_RGB = tuple(round(value * 255) for value in MEAN)


class MobileScreenshotDataset(Dataset):
    def __init__(self, frame: pd.DataFrame, training: bool = False):
        self.frame = frame.reset_index(drop=True)
        self.training = training
        self.color = ColorJitter(brightness=0.08, contrast=0.08) if training else None
        self.geometry = (
            RandomAffine(degrees=0, translate=(0.01, 0.01), scale=(0.97, 1.02), fill=PAD_RGB)
            if training
            else None
        )

    def __len__(self):
        return len(self.frame)

    def __getitem__(self, index):
        row = self.frame.iloc[index]
        with Image.open(row.path) as source:
            image = source.convert("RGB")
        image = ImageOps.contain(image, (IMG_SIZE, IMG_SIZE), method=Image.Resampling.BILINEAR)
        canvas = Image.new("RGB", (IMG_SIZE, IMG_SIZE), PAD_RGB)
        canvas.paste(image, ((IMG_SIZE - image.width) // 2, (IMG_SIZE - image.height) // 2))
        if self.training:
            canvas = self.color(canvas)
            canvas = self.geometry(canvas)
        pixels = np.asarray(canvas, dtype=np.float32) / 255.0
        tensor = torch.from_numpy(pixels).permute(2, 0, 1)
        mean = torch.tensor(MEAN, dtype=tensor.dtype).view(3, 1, 1)
        std = torch.tensor(STD, dtype=tensor.dtype).view(3, 1, 1)
        return (tensor - mean) / std, torch.tensor(float(row.label))


def run(archive_path: Path, seed: int = 42, epochs: int = 40, batch_size: int = 16):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(min(4, torch.get_num_threads()))
    settings = get_settings()
    data_dir = settings.data_dir / "training-source" / "screenshots" / "archive-1"
    frame, report = prepare_archive(archive_path, data_dir)
    trainval, test_idx = grouped_holdout(frame, 0.20, seed)
    trainval_frame = frame.iloc[trainval].reset_index(drop=True)
    train_rel, val_rel = grouped_holdout(trainval_frame, 0.20, seed + 1)
    train_frame = trainval_frame.iloc[train_rel].reset_index(drop=True)
    val_frame = trainval_frame.iloc[val_rel].reset_index(drop=True)
    test_frame = frame.iloc[test_idx].reset_index(drop=True)
    train_groups = set(train_frame.site_group)
    val_groups = set(val_frame.site_group)
    test_groups = set(test_frame.site_group)
    if train_groups & val_groups or train_groups & test_groups or val_groups & test_groups:
        raise RuntimeError("Registered-site leakage detected")

    model_id = str(uuid4())
    candidate = ROOT / "artifacts" / "candidates" / model_id
    candidate.mkdir(parents=True, exist_ok=False)
    client, db = connect(settings.mongodb_uri, settings.mongodb_database)
    admin = db.users.find_one({"email": settings.admin_email.strip().lower(), "role": "admin"})
    if not admin:
        raise PermissionError("An existing administrator account is required to register this model")
    owner_id = str(admin["_id"])
    dataset_id = str(uuid4())
    now = datetime.now(timezone.utc)
    db.datasets.insert_one(
        {
            "_id": dataset_id,
            "name": "Uploaded screenshot archive MobileNetV2 experiment",
            "dataset_type": "screenshot",
            "owner_id": owner_id,
            "source": "user-provided ZIP; provenance/license not included in archive",
            "source_sha256": report["source_archive_sha256"],
            "storage_ref": str((data_dir / "dataset_manifest.csv").resolve()),
            "validation_status": "approved",
            "sample_count": report["training_images"],
            "class_distribution": report["class_distribution"],
            "validation": report,
            "created_at": now,
        }
    )
    db.training_jobs.insert_one(
        {
            "_id": model_id,
            "job_type": "screenshot-mobilenetv2",
            "status": "running",
            "progress": 0.0,
            "owner_id": owner_id,
            "dataset_id": dataset_id,
            "config": {"architecture": "MobileNetV2", "seed": seed, "epochs": epochs, "batch_size": batch_size},
            "logs": [],
            "created_at": now,
            "updated_at": now,
        }
    )

    def log(message: str, progress: float):
        at = datetime.now(timezone.utc)
        print(message, flush=True)
        db.training_jobs.update_one(
            {"_id": model_id},
            {"$set": {"progress": progress, "updated_at": at}, "$push": {"logs": {"at": at, "message": message}}},
        )

    try:
        log(f"Prepared {len(frame)} deduplicated screenshots; site-disjoint train/validation/test={len(train_frame)}/{len(val_frame)}/{len(test_frame)}.", 0.05)
        base = timm.create_model("mobilenetv2_100", pretrained=True, num_classes=2)
        for parameter in base.parameters():
            parameter.requires_grad = False
        base.eval()
        train_loader = DataLoader(MobileScreenshotDataset(train_frame), batch_size=batch_size, shuffle=False, num_workers=0)
        aug_loader = DataLoader(MobileScreenshotDataset(train_frame, training=True), batch_size=batch_size, shuffle=False, num_workers=0)
        val_loader = DataLoader(MobileScreenshotDataset(val_frame), batch_size=batch_size, shuffle=False, num_workers=0)
        test_loader = DataLoader(MobileScreenshotDataset(test_frame), batch_size=batch_size, shuffle=False, num_workers=0)

        def extract(loader, label):
            xs, ys = [], []
            with torch.inference_mode():
                for index, (images, target) in enumerate(loader, 1):
                    pooled = base.forward_head(base.forward_features(images), pre_logits=True)
                    xs.append(pooled.cpu())
                    ys.append(target.cpu())
                    if index % 10 == 0 or index == len(loader):
                        log(f"{label} visual-feature batches {index}/{len(loader)}.", 0.08 + 0.3 * index / max(1, len(loader)))
            return torch.cat(xs), torch.cat(ys)

        train_x, train_y = extract(train_loader, "Train")
        aug_x, aug_y = extract(aug_loader, "Augmented train")
        val_x, val_y = extract(val_loader, "Validation")
        test_x, test_y = extract(test_loader, "Held-out test")
        train_x, train_y = torch.cat((train_x, aug_x)), torch.cat((train_y, aug_y))
        head = nn.Sequential(nn.Dropout(0.3), nn.Linear(base.num_features, 1))
        counts = np.bincount(train_frame.label.to_numpy(), minlength=2)
        loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor([counts[0] / max(1, counts[1])]))
        optimizer = torch.optim.Adam(head.parameters(), lr=0.001)
        data_loader = DataLoader(TensorDataset(train_x, train_y), batch_size=128, shuffle=True)
        best_weights, best_f1, best_threshold = None, -1.0, 0.5
        best_loss, stale, patience = float("inf"), 0, 5

        def predict(features, labels):
            head.eval()
            with torch.inference_mode():
                logits = head(features).squeeze(1)
                loss = float(loss_fn(logits, labels))
                probs = torch.sigmoid(logits).numpy()
            return loss, labels.numpy().astype(int), probs

        for epoch in range(1, epochs + 1):
            head.train()
            epoch_losses = []
            for features, labels in data_loader:
                logits = head(features).squeeze(1)
                loss = loss_fn(logits, labels)
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                optimizer.step()
                epoch_losses.append(float(loss.detach()))
            val_loss, val_y_np, val_probs = predict(val_x, val_y)
            thresholds = [i / 100 for i in range(20, 81)]
            threshold = max(thresholds, key=lambda x: f1_score(val_y_np, val_probs >= x, zero_division=0))
            val_f1 = float(f1_score(val_y_np, val_probs >= threshold, zero_division=0))
            log(f"Epoch {epoch}/{epochs}: train_loss={np.mean(epoch_losses):.4f}; val_loss={val_loss:.4f}; val_f1={val_f1:.4f}; threshold={threshold:.2f}.", 0.45 + 0.45 * epoch / epochs)
            if val_f1 > best_f1 or (val_f1 == best_f1 and val_loss < best_loss):
                best_f1, best_loss, best_threshold = val_f1, val_loss, float(threshold)
                best_weights = {key: value.detach().cpu().clone() for key, value in head.state_dict().items()}
                stale = 0
            else:
                stale += 1
                if stale >= patience:
                    log("Early stopping based on validation F1.", 0.92)
                    break
        if best_weights is None:
            raise RuntimeError("No valid MobileNetV2 checkpoint was produced")
        head.load_state_dict(best_weights)
        base.classifier = head
        base.eval()
        test_loss, test_y_np, test_probs = predict(test_x, test_y)
        metrics = metrics_for(test_y_np, test_probs, best_threshold)
        metrics.update({"test_loss": test_loss, "validation_f1": best_f1, "validation_threshold": best_threshold, "test_threshold_selected_on_validation": True})
        torch.save(base.state_dict(), candidate / "model.pt")
        manifest = {
            "model_id": model_id,
            "model_type": "screenshot-mobilenetv2",
            "architecture": "timm/mobilenetv2_100",
            "class_order": ["legitimate", "phishing"],
            "input_size": IMG_SIZE,
            "preprocessing_version": "rgb-letterbox-imagenet-normalize-mobilenetv2-v2",
            "classifier_dropout": 0.3,
            "threshold": best_threshold,
            "pretrained_source": "timm/mobilenetv2_100.ra_in1k",
            "training_strategy": "frozen_imagenet_backbone_with_dropout_sigmoid_head_and_light_augmentation",
            "dataset_id": dataset_id,
            "dataset_sha256": report["source_archive_sha256"],
            "random_seed": seed,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "torch_version": torch.__version__,
            "timm_version": timm.__version__,
        }
        (candidate / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        (candidate / "metrics.json").write_text(json.dumps({"metrics": metrics, "data": report, "split": {"train": len(train_frame), "validation": len(val_frame), "test": len(test_frame), "site_disjoint": True}}, indent=2), encoding="utf-8")
        registry_status = "candidate" if metrics["f1"] >= 0.70 else "rejected"
        db.model_registry.insert_one({"_id": model_id, "model_type": manifest["model_type"], "status": registry_status, "artifact_ref": str(candidate.resolve()), "dataset_id": dataset_id, "dataset_version": 1, "training_job_id": model_id, "preprocessing_version": manifest["preprocessing_version"], "threshold": best_threshold, "metrics": metrics, "created_at": datetime.now(timezone.utc)})
        db.model_metrics.insert_one({"_id": model_id, "model_version_id": model_id, **metrics, "created_at": datetime.now(timezone.utc)})
        db.training_jobs.update_one({"_id": model_id}, {"$set": {"status": "completed", "progress": 1.0, "metrics": metrics, "model_version_id": model_id, "updated_at": datetime.now(timezone.utc)}})
        db.audit_logs.insert_one({"actor_id": owner_id, "action": "model.screenshot_candidate.created" if registry_status == "candidate" else "model.screenshot_candidate.rejected", "target_id": model_id, "created_at": datetime.now(timezone.utc), "metadata": {"dataset_id": dataset_id, "f1": metrics["f1"], "reason": None if registry_status == "candidate" else "Held-out F1 below the configured 0.70 acceptance threshold"}})
        print(json.dumps({"model_id": model_id, "candidate": str(candidate), "data": report, "split": {"train": len(train_frame), "validation": len(val_frame), "test": len(test_frame)}, "metrics": metrics}, indent=2), flush=True)
        return model_id, metrics
    except Exception as exc:
        db.training_jobs.update_one({"_id": model_id}, {"$set": {"status": "failed", "failure_code": type(exc).__name__, "updated_at": datetime.now(timezone.utc)}, "$push": {"logs": {"at": datetime.now(timezone.utc), "message": "MobileNetV2 training failed; details kept in local console."}}})
        raise
    finally:
        client.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--batch-size", type=int, default=16)
    args = parser.parse_args()
    if not 4 <= args.epochs <= 40 or not 2 <= args.batch_size <= 64:
        parser.error("epochs must be 4..40 and batch size 2..64")
    run(args.archive.resolve(), args.seed, args.epochs, args.batch_size)
