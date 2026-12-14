"""Explicit, audited administrator provisioning and role migration."""

import argparse
from datetime import datetime, timezone
import re

from app.db import connect
from app.main import _hash_password
from app.settings import get_settings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--promote-existing",
        action="store_true",
        help="Interactively approve and audit promotion of an existing account.",
    )
    args = parser.parse_args()
    cfg = get_settings()
    client, db = connect(cfg.mongodb_uri, cfg.mongodb_database)
    try:
        email = cfg.admin_email.strip().casefold()
        account = db.users.find_one(
            {
                "$or": [
                    {"email_normalized": email},
                    {"email": {"$regex": "^" + re.escape(email) + "$", "$options": "i"}},
                ]
            }
        )
        now = datetime.now(timezone.utc)
        if account:
            if account.get("role") == "admin" and account.get("admin_bootstrapped"):
                print("The designated administrator is already provisioned; no changes were made.")
                return 0
            if not args.promote_existing:
                raise SystemExit(
                    "An account already uses the designated email. No role or password was changed. "
                    "For a deliberate role migration, use --promote-existing and confirm interactively."
                )
            if (
                input(f"Type {email} to authorize the audited role migration: ").strip().casefold()
                != email
            ):
                raise SystemExit("Confirmation did not match; no changes were made.")
            db.audit_logs.insert_one(
                {
                    "actor_id": "bootstrap:local-operator",
                    "action": "auth.admin_role_migration.requested",
                    "target_id": account["_id"],
                    "previous_role": account.get("role", "user"),
                    "created_at": now,
                }
            )
            db.users.update_one(
                {"_id": account["_id"]},
                {
                    "$set": {
                        "role": "admin",
                        "roles": ["ADMIN"],
                        "admin_bootstrapped": True,
                        "updated_at": now,
                    }
                },
            )
            db.audit_logs.insert_one(
                {
                    "actor_id": "bootstrap:local-operator",
                    "action": "auth.admin_role_migration.completed",
                    "target_id": account["_id"],
                    "created_at": datetime.now(timezone.utc),
                }
            )
            print(
                "Existing account role promoted and recorded in audit_logs. Password was unchanged."
            )
            return 0

        if len(cfg.admin_initial_password) < 7:
            parser.error("Set ADMIN_INITIAL_PASSWORD to a password of at least 7 characters first.")
        account_id = f"email:{email}"
        db.users.insert_one(
            {
                "_id": account_id,
                "id": account_id,
                "email": email,
                "email_normalized": email,
                "email_verified": False,
                "first_name": "",
                "last_name": "",
                "display_name": "PhishGuard Administrator",
                "name": "PhishGuard Administrator",
                "avatar": None,
                "role": "admin",
                "roles": ["ADMIN"],
                "auth_providers": ["password"],
                "password_hash": _hash_password(cfg.admin_initial_password),
                "admin_bootstrapped": True,
                "must_change_password": True,
                "profile_completed": False,
                "account_status": "active",
                "created_at": now,
                "updated_at": now,
            }
        )
        db.audit_logs.insert_one(
            {
                "actor_id": "bootstrap:local-operator",
                "action": "auth.admin_bootstrap.created",
                "target_id": account_id,
                "created_at": now,
            }
        )
        print(
            "Administrator created. The initial password is stored as an Argon2id hash and must be changed at first sign-in."
        )
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
