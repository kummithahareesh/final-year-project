"""Fine-tune the last MobileNetV2 blocks on the supplied screenshot dataset."""

# ruff: noqa: E402
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "ml"))

import numpy as np
import timm
import torch
from sklearn.metrics import f1_score
from torch import nn
from torch.utils.data import DataLoader

from app.db import connect
from app.settings import get_settings
from train_mobilenetv2 import IMG_SIZE, MobileScreenshotDataset
from train_screenshot import grouped_holdout, metrics_for, prepare_archive


def run(archive: Path, initial_candidate: str, seed: int = 43, epochs: int = 8, batch_size: int = 8):
    torch.manual_seed(seed)
    np.random.seed(seed)
    torch.set_num_threads(min(4, torch.get_num_threads()))
    settings = get_settings()
    data_dir = settings.data_dir / "training-source" / "screenshots" / "archive-1"
    frame, report = prepare_archive(archive, data_dir)
    trainval_idx, test_idx = grouped_holdout(frame, 0.20, seed)
    trainval = frame.iloc[trainval_idx].reset_index(drop=True)
    train_idx, val_idx = grouped_holdout(trainval, 0.20, seed + 1)
    train_frame = trainval.iloc[train_idx].reset_index(drop=True)
    val_frame = trainval.iloc[val_idx].reset_index(drop=True)
    test_frame = frame.iloc[test_idx].reset_index(drop=True)
    groups = [set(x.site_group) for x in [train_frame, val_frame, test_frame]]
    if groups[0] & groups[1] or groups[0] & groups[2] or groups[1] & groups[2]:
        raise RuntimeError("Registered-site leakage detected")

    client, db = connect(settings.mongodb_uri, settings.mongodb_database)
    admin = db.users.find_one({"email": settings.admin_email.strip().lower(), "role": "admin"})
    if not admin:
        client.close()
        raise PermissionError("Existing administrator required")
    source = ROOT / "artifacts" / "candidates" / initial_candidate
    if not (source / "model.pt").is_file():
        client.close()
        raise FileNotFoundError("Initial MobileNetV2 candidate checkpoint not found")

    model = timm.create_model("mobilenetv2_100", pretrained=False, num_classes=2)
    model.classifier = nn.Sequential(nn.Dropout(0.3), nn.Linear(model.num_features, 1))
    model.load_state_dict(torch.load(source / "model.pt", map_location="cpu", weights_only=True), strict=True)
    for name, parameter in model.named_parameters():
        parameter.requires_grad = name.startswith(("blocks.5.", "blocks.6.", "conv_head.", "bn2.", "classifier."))
    model.eval()

    loaders = {
        "train": DataLoader(MobileScreenshotDataset(train_frame, True), batch_size=batch_size, shuffle=True, num_workers=0),
        "val": DataLoader(MobileScreenshotDataset(val_frame), batch_size=batch_size, shuffle=False, num_workers=0),
        "test": DataLoader(MobileScreenshotDataset(test_frame), batch_size=batch_size, shuffle=False, num_workers=0),
    }
    counts = np.bincount(train_frame.label.to_numpy(), minlength=2)
    criterion = nn.BCEWithLogitsLoss(pos_weight=torch.tensor([counts[0] / max(1, counts[1])]))
    feature_params = [p for n, p in model.named_parameters() if p.requires_grad and not n.startswith("classifier.")]
    optimizer = torch.optim.AdamW(
        [{"params": feature_params, "lr": 5e-6}, {"params": model.classifier.parameters(), "lr": 5e-5}],
        weight_decay=1e-4,
    )
    model_id, dataset_id = str(uuid4()), str(uuid4())
    candidate = ROOT / "artifacts" / "candidates" / model_id
    candidate.mkdir(parents=True, exist_ok=False)
    owner_id, now = str(admin["_id"]), datetime.now(timezone.utc)
    db.datasets.insert_one({"_id": dataset_id, "name": "MobileNetV2 final-block fine-tune", "dataset_type": "screenshot", "owner_id": owner_id, "source": "user-provided ZIP; provenance/license not included", "source_sha256": report["source_archive_sha256"], "storage_ref": str((data_dir / "dataset_manifest.csv").resolve()), "validation_status": "approved", "sample_count": report["training_images"], "class_distribution": report["class_distribution"], "validation": report, "created_at": now})
    db.training_jobs.insert_one({"_id": model_id, "job_type": "screenshot-mobilenetv2-finetune", "status": "running", "progress": 0.0, "owner_id": owner_id, "dataset_id": dataset_id, "config": {"seed": seed, "epochs": epochs, "batch_size": batch_size, "initial_model": initial_candidate, "unfrozen_layers": ["blocks.5", "blocks.6", "conv_head", "bn2", "classifier"]}, "logs": [], "created_at": now, "updated_at": now})

    def log(message, progress):
        at = datetime.now(timezone.utc)
        print(message, flush=True)
        db.training_jobs.update_one({"_id": model_id}, {"$set": {"progress": progress, "updated_at": at}, "$push": {"logs": {"at": at, "message": message}}})

    def predict(loader, training=False):
        model.train(training)
        if training:
            # Freeze batch-normalization statistics for small-batch fine-tuning.
            for module in model.modules():
                if isinstance(module, nn.BatchNorm2d):
                    module.eval()
        losses, ys, probs = [], [], []
        with torch.set_grad_enabled(training):
            for images, labels in loader:
                logits = model(images).reshape(-1)
                loss = criterion(logits, labels)
                if training:
                    optimizer.zero_grad(set_to_none=True)
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                    optimizer.step()
                losses.append(float(loss.detach()))
                ys.extend(labels.to(torch.int64).cpu().tolist())
                probs.extend(torch.sigmoid(logits.detach()).cpu().tolist())
        return float(np.mean(losses)), np.asarray(ys), np.asarray(probs)

    try:
        log(f"Fine-tuning final MobileNetV2 blocks on {len(train_frame)} training screenshots; site-disjoint validation={len(val_frame)}, held-out test={len(test_frame)}.", 0.05)
        best_weights, best_f1, best_loss, best_threshold, stale = None, -1.0, float("inf"), 0.5, 0
        for epoch in range(1, epochs + 1):
            train_loss, _, _ = predict(loaders["train"], True)
            val_loss, y_val, p_val = predict(loaders["val"])
            thresholds = [i / 100 for i in range(20, 81)]
            threshold = max(thresholds, key=lambda value: f1_score(y_val, p_val >= value, zero_division=0))
            val_f1 = float(f1_score(y_val, p_val >= threshold, zero_division=0))
            log(f"Epoch {epoch}/{epochs}: train_loss={train_loss:.4f}; val_loss={val_loss:.4f}; val_f1={val_f1:.4f}; threshold={threshold:.2f}.", 0.08 + 0.82 * epoch / epochs)
            if val_f1 > best_f1 or (val_f1 == best_f1 and val_loss < best_loss):
                best_f1, best_loss, best_threshold = val_f1, val_loss, float(threshold)
                best_weights = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
                stale = 0
            else:
                stale += 1
                if stale >= 3:
                    log("Early stopping based on validation F1.", 0.92)
                    break
        if best_weights is None:
            raise RuntimeError("No fine-tuned checkpoint produced")
        model.load_state_dict(best_weights, strict=True)
        model.eval()
        test_loss, y_test, p_test = predict(loaders["test"])
        metrics = metrics_for(y_test, p_test, best_threshold)
        metrics.update({"test_loss": test_loss, "validation_f1": best_f1, "validation_threshold": best_threshold, "test_threshold_selected_on_validation": True})
        torch.save(best_weights, candidate / "model.pt")
        manifest = {"model_id": model_id, "model_type": "screenshot-mobilenetv2", "architecture": "timm/mobilenetv2_100", "class_order": ["legitimate", "phishing"], "input_size": IMG_SIZE, "preprocessing_version": "rgb-letterbox-imagenet-normalize-mobilenetv2-v2", "classifier_dropout": 0.3, "threshold": best_threshold, "pretrained_source": "timm/mobilenetv2_100.ra_in1k", "training_strategy": "fine_tune_final_mobilenetv2_blocks", "initial_model_id": initial_candidate, "dataset_id": dataset_id, "dataset_sha256": report["source_archive_sha256"], "random_seed": seed, "trained_at": datetime.now(timezone.utc).isoformat(), "torch_version": torch.__version__, "timm_version": timm.__version__}
        (candidate / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        (candidate / "metrics.json").write_text(json.dumps({"metrics": metrics, "data": report, "split": {"train": len(train_frame), "validation": len(val_frame), "test": len(test_frame), "site_disjoint": True}}, indent=2), encoding="utf-8")
        registry_status = "candidate" if metrics["f1"] >= 0.70 else "rejected"
        db.model_registry.insert_one({"_id": model_id, "model_type": manifest["model_type"], "status": registry_status, "artifact_ref": str(candidate.resolve()), "dataset_id": dataset_id, "dataset_version": 1, "training_job_id": model_id, "preprocessing_version": manifest["preprocessing_version"], "threshold": best_threshold, "metrics": metrics, "created_at": datetime.now(timezone.utc)})
        db.model_metrics.insert_one({"_id": model_id, "model_version_id": model_id, **metrics, "created_at": datetime.now(timezone.utc)})
        db.training_jobs.update_one({"_id": model_id}, {"$set": {"status": "completed", "progress": 1.0, "metrics": metrics, "model_version_id": model_id, "updated_at": datetime.now(timezone.utc)}})
        db.audit_logs.insert_one({"actor_id": owner_id, "action": "model.screenshot_candidate.created" if registry_status == "candidate" else "model.screenshot_candidate.rejected", "target_id": model_id, "created_at": datetime.now(timezone.utc), "metadata": {"dataset_id": dataset_id, "f1": metrics["f1"], "reason": None if registry_status == "candidate" else "Held-out F1 below the configured 0.70 acceptance threshold"}})
        print(json.dumps({"model_id": model_id, "candidate": str(candidate), "metrics": metrics, "dataset": report, "split": {"train": len(train_frame), "validation": len(val_frame), "test": len(test_frame)}}, indent=2), flush=True)
        return model_id, metrics
    except Exception as exc:
        db.training_jobs.update_one({"_id": model_id}, {"$set": {"status": "failed", "failure_code": type(exc).__name__, "updated_at": datetime.now(timezone.utc)}, "$push": {"logs": {"at": datetime.now(timezone.utc), "message": "Fine-tuning failed; details kept in local console."}}})
        raise
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--initial-candidate", required=True)
    parser.add_argument("--seed", type=int, default=43)
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=8)
    args = parser.parse_args()
    if not 3 <= args.epochs <= 20 or not 2 <= args.batch_size <= 32:
        parser.error("epochs must be 3..20 and batch size 2..32")
    run(args.archive.resolve(), args.initial_candidate, args.seed, args.epochs, args.batch_size)
