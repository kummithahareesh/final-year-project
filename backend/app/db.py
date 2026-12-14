from datetime import datetime, timezone

from pymongo import ASCENDING, DESCENDING, MongoClient, UpdateOne


APP_COLLECTIONS = (
    "users",
    "sessions",
    "scan_history",
    "uploaded_files",
    "feedback",
    "feedback_likes",
    "datasets",
    "training_jobs",
    "model_registry",
    "model_metrics",
    "audit_logs",
    "app_settings",
)


def _copy_collection(source, destination) -> None:
    """Copy records by _id without overwriting destination data or deleting source."""
    if source.name not in source.database.list_collection_names():
        return
    operations = [
        UpdateOne({"_id": document["_id"]}, {"$setOnInsert": document}, upsert=True)
        for document in source.find()
    ]
    if operations:
        destination.bulk_write(operations, ordered=False)


def _migrate_legacy_database(client: MongoClient, db) -> None:
    """Idempotently preserve the prior `phishguard` database in `phishguard_ai`."""
    if db.name != "phishguard_ai" or "phishguard" not in client.list_database_names():
        return
    legacy = client["phishguard"]
    for name in legacy.list_collection_names():
        target_name = {
            "analyses": "scan_history",
            "model_versions": "model_registry",
        }.get(name, name)
        if target_name in APP_COLLECTIONS or name in {"auth_attempts", "password_reset_tokens"}:
            _copy_collection(legacy[name], db[target_name])


def _ensure_collections(db) -> None:
    existing = set(db.list_collection_names())
    for name in APP_COLLECTIONS:
        if name not in existing:
            db.create_collection(name)
    db.app_settings.update_one(
        {"_id": "runtime"},
        {
            "$setOnInsert": {
                "created_at": datetime.now(timezone.utc),
                "hybrid_url_weight": 0.45,
                "hybrid_screenshot_weight": 0.55,
                "settings_version": 1,
            }
        },
        upsert=True,
    )


def connect(uri: str, name: str):
    client = MongoClient(uri, serverSelectionTimeoutMS=3000)
    client.admin.command("ping")
    db = client[name]
    _migrate_legacy_database(client, db)
    _ensure_collections(db)
    db.users.create_index("provider_id", unique=True, sparse=True)
    db.users.create_index("google_sub", unique=True, sparse=True)
    db.users.create_index("email_normalized", unique=True, sparse=True)
    db.users.create_index("display_name_key", unique=True, sparse=True)
    db.scan_history.create_index([("owner_id", ASCENDING), ("created_at", DESCENDING)])
    db.scan_history.create_index([("created_at", DESCENDING)])
    db.datasets.create_index([("owner_id", ASCENDING), ("created_at", DESCENDING)])
    db.training_jobs.create_index([("created_at", DESCENDING)])
    db.training_jobs.create_index([("owner_id", ASCENDING), ("created_at", DESCENDING)])
    db.model_registry.create_index([("created_at", DESCENDING)])
    db.model_metrics.create_index([("created_at", DESCENDING)])
    db.audit_logs.create_index([("created_at", DESCENDING)])
    db.feedback.create_index([("status", ASCENDING), ("created_at", DESCENDING)])
    db.feedback.create_index([("owner_id", ASCENDING), ("created_at", DESCENDING)])
    db.feedback_likes.create_index(
        [("feedback_id", ASCENDING), ("owner_id", ASCENDING)], unique=True
    )
    db.uploaded_files.create_index([("owner_id", ASCENDING), ("created_at", DESCENDING)])
    db.sessions.create_index("expires_at", expireAfterSeconds=0)
    db.auth_attempts.create_index("created_at", expireAfterSeconds=3600)
    db.password_reset_tokens.create_index("expires_at", expireAfterSeconds=0)
    return client, db
