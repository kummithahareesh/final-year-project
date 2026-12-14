# ruff: noqa: E402
"""Validate and register a local screenshot ZIP in PhishGuard's dataset registry.

Example from the project root:
  python ml/import_screenshot_dataset.py /path/to/Phish-irish.zip

The archive remains in the configured local file storage; MongoDB receives only
dataset metadata and the storage reference.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db import connect
from app.settings import get_settings
from train_screenshot import prepare_archive


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def import_dataset(archive_path: Path, name: str) -> dict:
    settings = get_settings()
    if not archive_path.is_file() or archive_path.suffix.lower() != ".zip":
        raise ValueError("Choose an existing ZIP archive")
    source_hash = file_sha256(archive_path)
    client, db = connect(settings.mongodb_uri, settings.mongodb_database)
    try:
        admin_email = settings.admin_email.strip().casefold()
        owner = db.users.find_one({"email_normalized": admin_email, "role": "admin"})
        if not owner:
            raise PermissionError(
                "The configured administrator must be provisioned first"
            )
        prior = db.datasets.find_one(
            {"owner_id": str(owner["_id"]), "source_archive_sha256": source_hash}
        )
        if prior:
            return {
                "id": prior["_id"],
                "status": "already_imported",
                "name": prior["name"],
            }

        prepared = (
            settings.data_dir
            / "training-source"
            / "screenshots"
            / f"phish-iris-{source_hash[:12]}"
        )
        frame, validation = prepare_archive(archive_path, prepared)
        if validation["training_images"] < 2 or frame["label"].nunique() != 2:
            raise ValueError(
                "Both screenshot classes must remain after duplicate/conflict removal"
            )

        dataset_id = str(uuid4())
        owner_key = hashlib.sha256(str(owner["_id"]).encode("utf-8")).hexdigest()
        storage_dir = settings.data_dir / "datasets" / owner_key
        storage_dir.mkdir(parents=True, exist_ok=True)
        destination = storage_dir / f"{dataset_id}.zip"
        temporary = storage_dir / f"{dataset_id}.zip.part"
        try:
            shutil.copyfile(archive_path, temporary)
            if file_sha256(temporary) != source_hash:
                raise OSError("Stored archive checksum did not match the source")
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
        frame["archive_path"] = str(destination.resolve())
        frame.to_csv(prepared / "dataset_manifest.csv", index=False)

        now = datetime.now(timezone.utc)
        record = {
            "_id": dataset_id,
            "owner_id": str(owner["_id"]),
            "name": name[:120] or "Phish-IRIS screenshot dataset",
            "description": "User-supplied screenshot dataset; labels mapped from its documented class folders.",
            "dataset_type": "screenshot",
            "source": "User-provided Phish-IRIS ZIP; licensing information was not included.",
            "filename": archive_path.name,
            "format": "zip",
            "size": destination.stat().st_size,
            "storage_ref": str(destination.resolve()),
            "manifest_ref": str((prepared / "dataset_manifest.csv").resolve()),
            "source_archive_sha256": source_hash,
            "label_mapping": {
                "legitimate": "Phish-IRIS/other/ (0)",
                "phishing": "Documented brand folders (1)",
                "categories": sorted(
                    {
                        str(category)
                        for category in frame["source_member"].map(
                            lambda value: Path(value).parts[1]
                        )
                    }
                ),
            },
            "sample_count": int(len(frame)),
            "source_sample_count": int(sum(validation["source_class_counts"].values())),
            "class_distribution": validation["class_distribution"],
            "validation_status": "approved",
            "status": "approved",
            "validation": validation,
            "version": 1,
            "retention": "Local training data; retain until an authorized administrator deletes it.",
            "created_at": now,
            "updated_at": now,
        }
        db.datasets.insert_one(record)
        db.uploaded_files.insert_one(
            {
                "_id": str(uuid4()),
                "owner_id": str(owner["_id"]),
                "dataset_id": dataset_id,
                "kind": "dataset_archive",
                "filename": archive_path.name,
                "content_type": "application/zip",
                "size": record["size"],
                "sha256": source_hash,
                "storage_ref": record["storage_ref"],
                "created_at": now,
            }
        )
        db.audit_logs.insert_one(
            {
                "actor_id": str(owner["_id"]),
                "action": "dataset.screenshot.imported_and_validated",
                "target_id": dataset_id,
                "created_at": now,
                "metadata": {
                    "sha256": source_hash,
                    "samples": len(frame),
                    "class_distribution": validation["class_distribution"],
                },
            }
        )
        return {
            "id": dataset_id,
            "status": "approved",
            "name": record["name"],
            "sample_count": record["sample_count"],
            "source_sample_count": record["source_sample_count"],
            "class_distribution": record["class_distribution"],
            "validation": validation,
            "storage_ref": record["storage_ref"],
        }
    finally:
        client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--name", default="Phish-IRIS screenshot dataset")
    args = parser.parse_args()
    result = import_dataset(args.archive.expanduser().resolve(), args.name)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
