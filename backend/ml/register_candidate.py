"""Register a locally trained BiLSTM/DenseNet candidate in MongoDB.

Artifacts are never activated by this command. Only the existing admin-protected API can
activate a validated candidate after it is visible in the model registry.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from app.db import connect
from app.settings import get_settings


def register(candidate_dir: Path) -> dict:
    settings = get_settings()
    root = (Path(__file__).resolve().parents[2] / "artifacts" / "candidates").resolve()
    candidate_dir = candidate_dir.resolve()
    if not candidate_dir.is_relative_to(root):
        raise ValueError("Candidate artifacts must be stored under artifacts/candidates")
    manifest_path, weights_path = candidate_dir / "manifest.json", candidate_dir / "model.pt"
    if not manifest_path.is_file() or not weights_path.is_file():
        raise ValueError("Candidate must contain manifest.json and model.pt")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    model_type = manifest.get("model_type")
    if model_type not in {"url-bilstm", "screenshot-densenet121"}:
        raise ValueError("Only the required BiLSTM and DenseNet121 models can be registered")
    model_id = str(manifest.get("model_id", ""))
    if not model_id or manifest.get("status") != "candidate":
        raise ValueError("Manifest must identify a model candidate")
    if model_type == "url-bilstm" and manifest.get("encoding_version") != "url-bytes-v2":
        raise ValueError("BiLSTM URL encoding version is incompatible")
    if model_type == "screenshot-densenet121" and manifest.get("architecture") != "densenet121":
        raise ValueError("Screenshot architecture is incompatible")

    artifact_sha256 = hashlib.sha256(weights_path.read_bytes()).hexdigest()
    now = datetime.now(timezone.utc)
    owner_email = settings.admin_email.strip().lower()
    client, db = connect(settings.mongodb_uri, settings.mongodb_database)
    try:
        admin = db.users.find_one({"email_normalized": owner_email, "role": "admin"})
        if not admin:
            raise PermissionError(
                "The provisioned administrator account is required to register candidates"
            )
        dataset_id = str(manifest.get("dataset_id") or manifest.get("dataset_sha256") or "")
        if len(dataset_id) < 12:
            raise ValueError("The model manifest must contain a stable dataset identifier")
        dataset_type = "url" if model_type == "url-bilstm" else "screenshot"
        db.datasets.update_one(
            {"_id": dataset_id},
            {
                "$setOnInsert": {
                    "_id": dataset_id,
                    "name": str(
                        manifest.get("dataset_source")
                        or manifest.get("dataset")
                        or "Training dataset"
                    )[:120],
                    "dataset_type": dataset_type,
                    "owner_id": str(admin["_id"]),
                    "source": str(
                        manifest.get("dataset")
                        or manifest.get("dataset_source")
                        or "user-provided local dataset"
                    ),
                    "source_sha256": str(manifest.get("dataset_sha256") or dataset_id),
                    "sample_count": int(
                        manifest.get("sample_count") or manifest.get("train_sample_count", 0)
                    ),
                    "validation_status": "approved",
                    "status": "approved",
                    "created_at": now,
                }
            },
            upsert=True,
        )
        metrics = manifest.get("test_metrics", {})
        record = {
            "_id": model_id,
            "model_type": model_type,
            "status": "candidate",
            "artifact_ref": str(candidate_dir),
            "artifact_sha256": artifact_sha256,
            "dataset_id": dataset_id,
            "training_job_id": model_id,
            "preprocessing_version": manifest.get("encoding_version")
            or manifest.get("preprocessing_version"),
            "threshold": float(manifest["threshold"]),
            "metrics": metrics,
            "created_at": now,
        }
        old = db.model_registry.find_one({"_id": model_id})
        if old and old.get("artifact_sha256") != artifact_sha256:
            raise ValueError("A registered model ID already points to a different artifact")
        db.model_registry.update_one({"_id": model_id}, {"$setOnInsert": record}, upsert=True)
        db.model_metrics.update_one(
            {"_id": model_id},
            {
                "$setOnInsert": {
                    "_id": model_id,
                    "model_version_id": model_id,
                    **metrics,
                    "created_at": now,
                }
            },
            upsert=True,
        )
        db.training_jobs.update_one(
            {"_id": model_id},
            {
                "$setOnInsert": {
                    "_id": model_id,
                    "job_type": model_type,
                    "status": "completed",
                    "progress": 1.0,
                    "owner_id": str(admin["_id"]),
                    "dataset_id": dataset_id,
                    "metrics": metrics,
                    "model_version_id": model_id,
                    "logs": [
                        {
                            "at": now,
                            "message": "Offline training completed; candidate awaits administrator review.",
                        }
                    ],
                    "created_at": now,
                    "updated_at": now,
                }
            },
            upsert=True,
        )
        return {
            "id": model_id,
            "model_type": model_type,
            "status": "candidate",
            "dataset_id": dataset_id,
        }
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate_dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(register(args.candidate_dir), indent=2))
