import csv
from datetime import datetime, timezone
import json
import shutil
from uuid import uuid4

from app.db import connect
from app.main import _activate_url_model
from app.services.inference import InferenceService
from app.services.url_features import extract_features
from app.settings import get_settings
from app.training.engine import run_url_training


def test_small_training_run_registers_candidate_and_supports_activation_rollback(
    tmp_path, monkeypatch
):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "url_model_path", tmp_path / "artifacts" / "url")
    client, db = connect(cfg.mongodb_uri, cfg.mongodb_database)
    dataset_id, job_id = str(uuid4()), str(uuid4())
    data_path = tmp_path / "training.csv"
    with data_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["url", "label"])
        writer.writeheader()
        for index in range(30):
            domain = f"sample{index}.com"
            writer.writerow(
                {"url": f"http://{domain}/login/verify?account={index}", "label": "phish"}
            )
            writer.writerow(
                {"url": f"http://{domain}/secure/account?session={index}", "label": "phish"}
            )
            writer.writerow({"url": f"https://{domain}/articles/{index}", "label": "benign"})
            writer.writerow({"url": f"https://{domain}/products/about/{index}", "label": "benign"})
    db.datasets.insert_one(
        {
            "_id": dataset_id,
            "validation_status": "approved",
            "storage_ref": str(data_path),
            "version": 1,
            "label_mapping": {
                "url_column": "url",
                "label_column": "label",
                "phishing_label": "phish",
                "legitimate_label": "benign",
            },
        }
    )
    job = {
        "_id": job_id,
        "dataset_id": dataset_id,
        "config": {"n_estimators": 50, "max_depth": 2, "learning_rate": 0.1, "random_seed": 11},
    }
    db.training_jobs.insert_one(
        {**job, "status": "running", "logs": [], "created_at": datetime.now(timezone.utc)}
    )
    try:
        run_url_training(db, job, cfg.url_model_path.parent)
        model = db.model_registry.find_one({"_id": job_id})
        completed = db.training_jobs.find_one({"_id": job_id})
        assert model["status"] == "candidate"
        assert "f1" in model["metrics"] and "roc_auc" in model["metrics"]
        assert completed["status"] == "completed"
        assert completed["progress"] == 1.0
        assert model["status"] == "candidate"
        actor = {"id": "test-admin"}
        _activate_url_model(job_id, actor, db)
        assert db.model_registry.find_one({"_id": job_id})["status"] == "active"
        second_id = str(uuid4())
        original_dir = tmp_path / "artifacts" / "candidates" / job_id
        second_dir = tmp_path / "artifacts" / "candidates" / second_id
        shutil.copytree(original_dir, second_dir)
        manifest_file = second_dir / "manifest.json"
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        manifest["model_id"] = second_id
        manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
        second_model = {key: value for key, value in model.items() if key != "_id"}
        second_model.update(
            {"_id": second_id, "status": "candidate", "artifact_ref": str(second_dir)}
        )
        db.model_registry.insert_one(second_model)
        _activate_url_model(second_id, actor, db)
        assert db.model_registry.find_one({"_id": job_id})["status"] == "archived"
        _activate_url_model(job_id, actor, db)
        probability, active_version, threshold = InferenceService(
            cfg.url_model_path, tmp_path / "none"
        ).url_probability(extract_features("https://sample1.com/home")[0])
        assert active_version == job_id
        assert 0 <= probability <= 1 and 0 <= threshold <= 1
    finally:
        db.datasets.delete_one({"_id": dataset_id})
        db.model_registry.delete_one({"_id": job_id})
        db.model_metrics.delete_one({"_id": job_id})
        db.model_registry.delete_one({"_id": second_id}) if "second_id" in locals() else None
        db.audit_logs.delete_many({"target_id": {"$in": [job_id, locals().get("second_id", "")]}})
        db.training_jobs.delete_one({"_id": job_id})
        client.close()
