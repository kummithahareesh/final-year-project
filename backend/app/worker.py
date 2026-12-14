import time
from datetime import datetime, timezone
from pathlib import Path

from pymongo import ReturnDocument

from app.db import connect
from app.settings import get_settings
from app.training.engine import run_url_training


def main():
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    _, db = connect(settings.mongodb_uri, settings.mongodb_database)
    now = datetime.now(timezone.utc)
    db.training_jobs.update_many(
        {"status": "running"},
        {
            "$set": {"status": "failed", "failure_code": "worker_interrupted", "updated_at": now},
            "$push": {
                "logs": {"at": now, "message": "Worker restarted before this job completed."}
            },
        },
    )
    print("PhishGuard URL training worker ready", flush=True)
    while True:
        job = db.training_jobs.find_one_and_update(
            {"status": "queued"},
            {
                "$set": {
                    "status": "running",
                    "started_at": datetime.now(timezone.utc),
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            sort=[("created_at", 1)],
            return_document=ReturnDocument.AFTER,
        )
        if not job:
            time.sleep(2)
            continue
        try:
            run_url_training(db, job, Path(settings.url_model_path).parent)
        except Exception as exc:
            message = (
                "Training failed: " + str(exc)[:250]
                if isinstance(exc, ValueError)
                else "internal training error"
            )
            db.training_jobs.update_one(
                {"_id": job["_id"]},
                {
                    "$set": {
                        "status": "failed",
                        "failure_code": type(exc).__name__,
                        "updated_at": datetime.now(timezone.utc),
                    },
                    "$push": {"logs": {"at": datetime.now(timezone.utc), "message": message}},
                },
            )


if __name__ == "__main__":
    main()
