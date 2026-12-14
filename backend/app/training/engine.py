from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit
from xgboost import XGBClassifier

from app.services.url_features import extract_features
from app.services.domains import registered_domain


def _log(db, job_id: str, message: str, progress: float):
    db.training_jobs.update_one(
        {"_id": job_id},
        {
            "$set": {"progress": progress, "updated_at": datetime.now(timezone.utc)},
            "$push": {"logs": {"at": datetime.now(timezone.utc), "message": message}},
        },
    )


def run_url_training(db, job: dict, artifacts_dir: Path):
    job_id = job["_id"]
    config = job["config"]
    dataset = db.datasets.find_one({"_id": job["dataset_id"], "validation_status": "approved"})
    if not dataset:
        raise ValueError("Selected dataset is no longer approved")
    frame = pd.read_csv(dataset["storage_ref"])
    mapping = dataset["label_mapping"]
    required = {mapping["url_column"], mapping["label_column"]}
    if not required.issubset(frame.columns):
        raise ValueError("Dataset columns changed after validation")
    label_values = {mapping["phishing_label"]: 1, mapping["legitimate_label"]: 0}
    frame = frame[frame[mapping["label_column"]].astype(str).isin(label_values)].copy()
    features, labels, groups = [], [], []
    for _, row in frame.iterrows():
        try:
            extracted, _ = extract_features(str(row[mapping["url_column"]]))
            features.append(extracted)
            labels.append(label_values[str(row[mapping["label_column"]])])
            groups.append(registered_domain(str(row[mapping["url_column"]])))
        except (ValueError, IndexError):
            continue
    if len(set(labels)) != 2 or len(features) < 50:
        raise ValueError("At least 50 valid rows with both explicit classes are required")
    X, y, domains = pd.DataFrame(features), pd.Series(labels), pd.Series(groups)
    _log(db, job_id, "Extracted static URL features from validated rows.", 0.2)
    if db.training_jobs.find_one({"_id": job_id, "cancel_requested": True}):
        db.training_jobs.update_one({"_id": job_id}, {"$set": {"status": "cancelled"}})
        return
    split_test = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=config["random_seed"])
    train_val_idx, test_idx = next(split_test.split(X, y, groups=domains))
    train_val_groups = domains.iloc[train_val_idx]
    split_val = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=config["random_seed"] + 1)
    train_rel, val_rel = next(
        split_val.split(X.iloc[train_val_idx], y.iloc[train_val_idx], groups=train_val_groups)
    )
    train_idx, val_idx = train_val_idx[train_rel], train_val_idx[val_rel]
    if (
        y.iloc[train_idx].nunique() < 2
        or y.iloc[val_idx].nunique() < 2
        or y.iloc[test_idx].nunique() < 2
    ):
        raise ValueError(
            "Domain-grouped partitions must each contain both classes; add more distinct domains"
        )
    _log(
        db, job_id, "Created domain-disjoint train, validation, and held-out test partitions.", 0.3
    )
    model = XGBClassifier(
        n_estimators=config["n_estimators"],
        max_depth=config["max_depth"],
        learning_rate=config["learning_rate"],
        random_state=config["random_seed"],
        n_jobs=2,
        eval_metric="logloss",
        tree_method="hist",
        early_stopping_rounds=25,
    )
    model.fit(
        X.iloc[train_idx],
        y.iloc[train_idx],
        eval_set=[(X.iloc[val_idx], y.iloc[val_idx])],
        verbose=False,
    )
    val_probs = model.predict_proba(X.iloc[val_idx])[:, 1]
    thresholds = [step / 100 for step in range(20, 81)]
    threshold = max(
        thresholds, key=lambda t: f1_score(y.iloc[val_idx], val_probs >= t, zero_division=0)
    )
    _log(
        db, job_id, "Trained XGBoost and selected the operating threshold on validation data.", 0.8
    )
    if db.training_jobs.find_one({"_id": job_id, "cancel_requested": True}):
        db.training_jobs.update_one({"_id": job_id}, {"$set": {"status": "cancelled"}})
        return
    test_probs = model.predict_proba(X.iloc[test_idx])[:, 1]
    predictions = test_probs >= threshold
    metrics = {
        "accuracy": float(accuracy_score(y.iloc[test_idx], predictions)),
        "precision": float(precision_score(y.iloc[test_idx], predictions, zero_division=0)),
        "recall": float(recall_score(y.iloc[test_idx], predictions, zero_division=0)),
        "f1": float(f1_score(y.iloc[test_idx], predictions, zero_division=0)),
        "roc_auc": float(roc_auc_score(y.iloc[test_idx], test_probs)),
        "confusion_matrix": confusion_matrix(y.iloc[test_idx], predictions, labels=[0, 1]).tolist(),
        "test_sample_count": int(len(test_idx)),
        "class_distribution": {
            "legitimate": int((y.iloc[test_idx] == 0).sum()),
            "phishing": int((y.iloc[test_idx] == 1).sum()),
        },
    }
    candidate_dir = artifacts_dir / "candidates" / job_id
    candidate_dir.mkdir(parents=True, exist_ok=True)
    model.save_model(candidate_dir / "model.json")
    manifest = {
        "model_id": job_id,
        "feature_names": list(X.columns),
        "preprocessing_version": "url-static-v1",
        "threshold": threshold,
        "best_iteration": int(model.best_iteration),
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    import json

    (candidate_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    model_version = {
        "_id": job_id,
        "model_type": "url-xgboost",
        "status": "candidate",
        "artifact_ref": str(candidate_dir),
        "dataset_id": dataset["_id"],
        "dataset_version": dataset.get("version", 1),
        "training_job_id": job_id,
        "preprocessing_version": "url-static-v1",
        "threshold": threshold,
        "metrics": metrics,
        "created_at": datetime.now(timezone.utc),
    }
    db.model_registry.insert_one(model_version)
    db.model_metrics.insert_one(
        {
            "_id": job_id,
            "model_version_id": job_id,
            **metrics,
            "created_at": datetime.now(timezone.utc),
        }
    )
    db.training_jobs.update_one(
        {"_id": job_id},
        {
            "$set": {
                "status": "completed",
                "progress": 1.0,
                "metrics": metrics,
                "model_version_id": job_id,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    _log(
        db,
        job_id,
        "Evaluation complete. Model saved as a candidate; activation requires an administrator action.",
        1.0,
    )
