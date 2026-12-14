from datetime import datetime, timezone
from hashlib import sha256

from fastapi import HTTPException, Request


def optional_user(request: Request) -> dict | None:
    session_token = request.session.get("session_id") if request.session else None
    db = getattr(request.app.state, "db", None)
    if db is None or not session_token:
        return None
    session_id = sha256(session_token.encode("utf-8")).hexdigest()
    session = db.sessions.find_one(
        {"_id": session_id, "expires_at": {"$gt": datetime.now(timezone.utc)}}
    )
    if not session:
        return None
    record = db.users.find_one({"_id": session.get("user_id")})
    if not record or record.get("account_status", "active") != "active":
        return None
    role = record.get("role", "user")
    if role not in {"admin", "moderator", "user"}:
        role = "user"
    return {
        "id": record["_id"],
        "email": record.get("email", ""),
        "email_verified": bool(record.get("email_verified", False)),
        "name": record.get("display_name") or record.get("name") or record.get("email", "User"),
        "avatar": record.get("avatar"),
        "role": role,
        "roles": [role.upper()],
        "profile_completed": bool(record.get("profile_completed", False)),
        "must_change_password": bool(record.get("must_change_password", False)),
    }


def current_user(request: Request) -> dict:
    user = optional_user(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthenticated", "message": "Sign in required"},
        )
    return user


def require_completed_profile(request: Request) -> dict:
    user = current_user(request)
    if user["must_change_password"]:
        raise HTTPException(
            status_code=428,
            detail={"code": "password_change_required", "message": "Change your initial password to continue"},
        )
    if not user["profile_completed"]:
        raise HTTPException(
            status_code=428,
            detail={"code": "profile_completion_required", "message": "Complete your profile to continue"},
        )
    return user


def require_roles(*roles: str):
    allowed = {role.casefold() for role in roles}

    def dependency(request: Request):
        user = current_user(request)
        if user["must_change_password"]:
            raise HTTPException(
                status_code=428,
                detail={"code": "password_change_required", "message": "Change your initial password to continue"},
            )
        if not user["profile_completed"]:
            raise HTTPException(
                status_code=428,
                detail={"code": "profile_completion_required", "message": "Complete your profile to continue"},
            )
        if user["role"] not in allowed:
            raise HTTPException(
                status_code=403,
                detail={"code": "forbidden", "message": "Insufficient permissions"},
            )
        return user

    return dependency
