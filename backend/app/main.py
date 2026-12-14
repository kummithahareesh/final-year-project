from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from hashlib import scrypt, sha256
import hmac
import json
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import smtplib
from email.message import EmailMessage
import shutil
from uuid import uuid4
from urllib.parse import urlsplit
from pymongo.errors import DuplicateKeyError

import pandas as pd
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from authlib.integrations.starlette_client import OAuth
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.db import connect
from app.schemas import (
    DatasetImport,
    EmailLogin,
    EmailRegistration,
    FeedbackModeration,
    FeedbackSubmission,
    GoogleCredential,
    InitialPasswordChange,
    PasswordReset,
    PasswordResetRequest,
    ProfileCompletion,
    URLAnalysisRequest,
    URLTrainingRequest,
)
from app.security import current_user, optional_user, require_completed_profile, require_roles
from app.services.ml_inference import MLInferenceService, ModelUnavailable
from app.services.dataset_validation import inspect_dataset
from app.services.domains import registered_domain
from app.services.url_features import extract_features
from app.settings import get_settings

cfg = get_settings()
PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)


def owner_storage_key(owner_id: str) -> str:
    return sha256(owner_id.encode("utf-8")).hexdigest()


def _hash_password(password: str, salt: bytes | None = None) -> str:
    return PASSWORD_HASHER.hash(password)


def _verify_password(password: str, encoded: str) -> bool:
    if encoded.startswith("scrypt$"):
        try:
            _, salt_hex, expected_hex = encoded.split("$", 2)
            actual = scrypt(
                password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32
            )
            return hmac.compare_digest(actual.hex(), expected_hex)
        except (ValueError, TypeError):
            return False
    try:
        return PASSWORD_HASHER.verify(encoded, password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


_DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash("phishguard-dummy-password-value")


def _consume_auth_attempt(db, request: Request, identity: str, limit: int = 8) -> None:
    now = datetime.now(timezone.utc)
    client_ip = request.client.host if request.client else "unknown"
    key = sha256(f"{identity.casefold()}:{client_ip}".encode()).hexdigest()
    since = now - timedelta(minutes=15)
    if db.auth_attempts.count_documents({"key": key, "created_at": {"$gt": since}}) >= limit:
        raise HTTPException(
            429, detail={"code": "rate_limited", "message": "Please wait before trying again."}
        )
    db.auth_attempts.insert_one({"key": key, "created_at": now})


def _start_user_session(request: Request, db, user: dict) -> None:
    prior_id = request.session.get("session_id") if request.session else None
    if prior_id:
        db.sessions.delete_one({"_id": sha256(prior_id.encode("utf-8")).hexdigest()})
    session_id = token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.sessions.insert_one(
        {
            "_id": sha256(session_id.encode("utf-8")).hexdigest(),
            "user_id": user["_id"],
            "created_at": now,
            "expires_at": now + timedelta(hours=cfg.session_ttl_hours),
        }
    )
    request.session.clear()
    request.session["session_id"] = session_id


def _auth_audit(db, action: str, actor_id: str) -> None:
    db.audit_logs.insert_one(
        {"action": action, "actor_id": actor_id, "created_at": datetime.now(timezone.utc)}
    )


def _send_reset_email(email: str, token: str) -> None:
    message = EmailMessage()
    message["Subject"] = "Reset your PhishGuard AI password"
    message["From"] = cfg.smtp_from_email
    message["To"] = email
    message.set_content(
        f"Use this one-time link to reset your password: {cfg.frontend_origin}/login#reset={token}\n"
        "This link expires in 30 minutes. If you did not request it, you can ignore this message."
    )
    with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10) as server:
        server.starttls()
        if cfg.smtp_username:
            server.login(cfg.smtp_username, cfg.smtp_password)
        server.send_message(message)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if cfg.app_env == "production" and (
        len(cfg.session_secret) < 32
        or cfg.session_secret.startswith(("replace-with-", "development-only-"))
    ):
        raise RuntimeError("SESSION_SECRET must contain at least 32 characters in production")
    if cfg.app_env == "production" and (not cfg.google_client_id or not cfg.google_client_secret):
        raise RuntimeError("Google OAuth credentials are required in production")
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    oauth = OAuth()
    if cfg.google_client_id and cfg.google_client_secret:
        oauth.register(
            name="google",
            client_id=cfg.google_client_id,
            client_secret=cfg.google_client_secret,
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )
    app.state.oauth = oauth
    try:
        app.state.mongo_client, app.state.db = connect(cfg.mongodb_uri, cfg.mongodb_database)
    except Exception:
        app.state.mongo_client, app.state.db = None, None
    app.state.inference = MLInferenceService(cfg.url_model_path.parent)
    yield
    if app.state.mongo_client:
        app.state.mongo_client.close()


app = FastAPI(
    title="PhishGuard AI API",
    version="0.1.0",
    openapi_url="/api/v1/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(
    SessionMiddleware,
    secret_key=cfg.session_secret or "development-only-change-this-session-secret-32",
    same_site="lax",
    https_only=cfg.app_env == "production",
    max_age=cfg.session_ttl_hours * 3600,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=(
        sorted(
            {
                cfg.frontend_origin.rstrip("/"),
                "http://localhost:3000",
                "http://127.0.0.1:3000",
            }
        )
        if cfg.app_env == "development"
        else [cfg.frontend_origin.rstrip("/")]
    ),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)


class OriginProtectionMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            allowed_origins = {cfg.frontend_origin.rstrip("/")}
            if cfg.app_env == "development":
                allowed_origins.update({"http://localhost:3000", "http://127.0.0.1:3000"})
            if origin and origin.rstrip("/") not in allowed_origins:
                return JSONResponse(
                    status_code=403,
                    content={
                        "detail": {
                            "code": "csrf_origin_rejected",
                            "message": "Request origin is not allowed",
                        }
                    },
                )
        return await call_next(request)


app.add_middleware(OriginProtectionMiddleware)


def database(request: Request):
    db = request.app.state.db
    if db is None:
        raise HTTPException(
            503, detail={"code": "database_unavailable", "message": "MongoDB is unavailable"}
        )
    return db


@app.get("/health")
def health(request: Request):
    return {
        "status": "ok",
        "database": "connected" if request.app.state.db is not None else "unavailable",
        "models": request.app.state.inference.readiness(),
    }


@app.get("/api/v1/auth/me")
def me(request: Request):
    user = optional_user(request)
    return {
        "user": user,
        "mock_auth_enabled": False,
        "google_auth_enabled": bool(cfg.google_client_id),
        "google_client_id": cfg.google_client_id or None,
    }


def _find_email_user(db, email: str):
    return db.users.find_one(
        {
            "$or": [
                {"email_normalized": email},
                {"email": {"$regex": "^" + re.escape(email) + "$", "$options": "i"}},
            ]
        }
    )


def _public_record(user: dict) -> dict:
    role = user.get("role", "user")
    if role not in {"user", "moderator", "admin"}:
        role = "user"
    return {
        "id": user["_id"],
        "email": user.get("email", ""),
        "email_verified": bool(user.get("email_verified", False)),
        "name": user.get("display_name") or user.get("name") or user.get("email", "User"),
        "avatar": user.get("avatar"),
        "role": role,
        "roles": [role.upper()],
        "profile_completed": bool(user.get("profile_completed", False)),
        "must_change_password": bool(user.get("must_change_password", False)),
    }


def _validate_email(email: str) -> str:
    normalized = email.strip().casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized):
        raise HTTPException(
            422, detail={"code": "invalid_email", "message": "Enter a valid email address."}
        )
    return normalized


def _validate_profile_fields(body: ProfileCompletion) -> dict:
    profile = body.model_dump()
    for key in ("first_name", "last_name", "display_name"):
        profile[key] = profile[key].strip()
        if not profile[key]:
            raise HTTPException(
                422,
                detail={
                    "code": "invalid_profile",
                    "message": f"{key.replace('_', ' ').title()} is required.",
                },
            )
    profile["education"] = (
        {"institution": profile.pop("college"), "degree": profile.pop("course")}
        if body.profession_type == "student"
        else None
    )
    profile["employment"] = (
        {"job_title": profile.pop("job_title"), "company": profile.pop("company")}
        if body.profession_type == "working_professional"
        else None
    )
    return profile


def _display_name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def _display_name_available(db, name: str, exclude_id: str | None = None) -> bool:
    cleaned = " ".join(name.split())
    query = {
        "$or": [
            {"display_name_key": _display_name_key(cleaned)},
            {"display_name": {"$regex": "^" + re.escape(cleaned) + "$", "$options": "i"}},
        ]
    }
    if exclude_id:
        query["_id"] = {"$ne": exclude_id}
    return db.users.find_one(query, {"_id": 1}) is None


def _display_name_suggestions(
    db, first_name: str, last_name: str, exclude_id: str | None = None
) -> list[str]:
    first = re.sub(r"[^a-z0-9]+", "", first_name.casefold()) or "member"
    last = re.sub(r"[^a-z0-9]+", "", last_name.casefold())
    candidates = [f"{first}.{last[0]}" if last else first]
    if last:
        candidates.extend([f"{first}.{last}", f"{first}_{last}", f"{first}{last[0]}"])
    candidates.extend(f"{first}{number}" for number in range(2, 31))
    result: list[str] = []
    for candidate in candidates:
        if candidate not in result and _display_name_available(db, candidate, exclude_id):
            result.append(candidate)
        if len(result) == 4:
            break
    return result


@app.get("/api/v1/auth/display-name-options")
def display_name_options(
    first_name: str = Query(min_length=1, max_length=80),
    last_name: str = Query(min_length=1, max_length=80),
    name: str = Query(min_length=2, max_length=80),
    user=Depends(current_user),
    db=Depends(database),
):
    cleaned = " ".join(name.split())
    if not cleaned:
        raise HTTPException(
            422, detail={"code": "invalid_display_name", "message": "Enter a display name."}
        )
    available = _display_name_available(db, cleaned, user["id"])
    suggestions = (
        []
        if available
        else _display_name_suggestions(db, first_name.strip(), last_name.strip(), user["id"])
    )
    return {"available": available, "suggestions": suggestions}


@app.post("/api/v1/auth/register")
def register_email(body: EmailRegistration, request: Request, db=Depends(database)):
    email = _validate_email(body.email)
    display_name = body.name.strip()
    if not display_name:
        raise HTTPException(422, detail={"code": "invalid_name", "message": "Enter your name."})
    _consume_auth_attempt(db, request, "register:" + email, limit=5)
    if _find_email_user(db, email):
        raise HTTPException(
            409,
            detail={
                "code": "account_exists",
                "message": "An account with this email already exists.",
            },
        )
    now = datetime.now(timezone.utc)
    user_id = f"email:{email}"
    user = {
        "_id": user_id,
        "id": user_id,
        "email": email,
        "email_normalized": email,
        "email_verified": False,
        "name": display_name,
        "display_name": display_name,
        "avatar": None,
        "role": "user",
        "roles": ["USER"],
        "auth_providers": ["password"],
        "password_hash": _hash_password(body.password),
        "profile_completed": False,
        "account_status": "active",
        "created_at": now,
        "updated_at": now,
        "last_login_at": now,
    }
    try:
        db.users.insert_one(user)
    except Exception as exc:
        raise HTTPException(
            409,
            detail={
                "code": "account_exists",
                "message": "An account with this email already exists.",
            },
        ) from exc
    _auth_audit(db, "auth.register", user_id)
    return {"message": "Account created successfully. Sign in to continue."}


@app.post("/api/v1/auth/password/login")
def login_email(body: EmailLogin, request: Request, db=Depends(database)):
    email = _validate_email(body.email)
    _consume_auth_attempt(db, request, "login:" + email)
    user = _find_email_user(db, email)
    encoded = user.get("password_hash") if user else None
    verified = _verify_password(body.password, encoded or _DUMMY_PASSWORD_HASH)
    if not user or not encoded or not verified or user.get("account_status", "active") != "active":
        _auth_audit(db, "auth.login.failed", "email:" + sha256(email.encode()).hexdigest())
        raise HTTPException(
            401,
            detail={"code": "invalid_credentials", "message": "Email or password is incorrect."},
        )
    now = datetime.now(timezone.utc)
    changes = {"last_login_at": now, "updated_at": now}
    if encoded.startswith("scrypt$"):
        changes["password_hash"] = _hash_password(body.password)
    db.users.update_one({"_id": user["_id"]}, {"$set": changes})
    user.update(changes)
    _start_user_session(request, db, user)
    _auth_audit(db, "auth.login", user["_id"])
    return {"user": _public_record(user)}


@app.post("/api/v1/auth/change-initial-password")
def change_initial_password(
    body: InitialPasswordChange, request: Request, user=Depends(current_user), db=Depends(database)
):
    record = db.users.find_one({"_id": user["id"]})
    if not record or not record.get("must_change_password"):
        raise HTTPException(
            409,
            detail={
                "code": "password_change_not_required",
                "message": "No initial password change is required.",
            },
        )
    if not _verify_password(body.current_password, record.get("password_hash", "")):
        raise HTTPException(
            401, detail={"code": "invalid_credentials", "message": "Current password is incorrect."}
        )
    now = datetime.now(timezone.utc)
    db.users.update_one(
        {"_id": record["_id"]},
        {
            "$set": {"password_hash": _hash_password(body.new_password), "updated_at": now},
            "$unset": {"must_change_password": ""},
        },
    )
    _auth_audit(db, "auth.initial_password_changed", user["id"])
    return {"user": {**user, "must_change_password": False}}


@app.post("/api/v1/auth/complete-profile")
def complete_profile(body: ProfileCompletion, user=Depends(current_user), db=Depends(database)):
    if user["must_change_password"]:
        raise HTTPException(
            428,
            detail={
                "code": "password_change_required",
                "message": "Change your initial password to continue",
            },
        )
    fields = _validate_profile_fields(body)
    fields["display_name_key"] = _display_name_key(fields["display_name"])
    if not _display_name_available(db, fields["display_name"], user["id"]):
        raise HTTPException(
            409,
            detail={
                "code": "display_name_taken",
                "message": "That display name is already in use. Choose one of these suggestions.",
                "suggestions": _display_name_suggestions(
                    db, fields["first_name"], fields["last_name"], user["id"]
                ),
            },
        )
    now = datetime.now(timezone.utc)
    fields.update({"profile_completed": True, "profile_completed_at": now, "updated_at": now})
    try:
        db.users.update_one({"_id": user["id"]}, {"$set": fields})
    except DuplicateKeyError as exc:
        raise HTTPException(
            409,
            detail={
                "code": "display_name_taken",
                "message": "That display name is already in use. Choose another one.",
                "suggestions": _display_name_suggestions(
                    db, fields["first_name"], fields["last_name"], user["id"]
                ),
            },
        ) from exc
    _auth_audit(db, "profile.completed", user["id"])
    record = db.users.find_one({"_id": user["id"]})
    return {
        "user": _public_record(record),
        "profile": {
            key: record.get(key)
            for key in (
                "first_name",
                "last_name",
                "display_name",
                "profession_type",
                "age",
                "education",
                "employment",
                "profile_completed",
                "profile_completed_at",
            )
        },
    }


@app.patch("/api/v1/auth/profile")
def update_profile(
    body: ProfileCompletion, user=Depends(require_completed_profile), db=Depends(database)
):
    fields = _validate_profile_fields(body)
    fields["display_name_key"] = _display_name_key(fields["display_name"])
    if not _display_name_available(db, fields["display_name"], user["id"]):
        raise HTTPException(
            409,
            detail={
                "code": "display_name_taken",
                "message": "That display name is already in use. Choose one of these suggestions.",
                "suggestions": _display_name_suggestions(
                    db, fields["first_name"], fields["last_name"], user["id"]
                ),
            },
        )
    fields["updated_at"] = datetime.now(timezone.utc)
    try:
        db.users.update_one({"_id": user["id"]}, {"$set": fields})
    except DuplicateKeyError as exc:
        raise HTTPException(
            409,
            detail={
                "code": "display_name_taken",
                "message": "That display name is already in use. Choose another one.",
                "suggestions": _display_name_suggestions(
                    db, fields["first_name"], fields["last_name"], user["id"]
                ),
            },
        ) from exc
    _auth_audit(db, "profile.updated", user["id"])
    record = db.users.find_one({"_id": user["id"]})
    return {"user": _public_record(record), "profile": fields}


@app.get("/api/v1/auth/profile")
def get_profile(user=Depends(current_user), db=Depends(database)):
    record = db.users.find_one({"_id": user["id"]})
    if not record:
        raise HTTPException(
            404, detail={"code": "profile_not_found", "message": "Profile not found"}
        )
    return {
        "user": _public_record(record),
        "profile": {
            key: record.get(key)
            for key in (
                "first_name",
                "last_name",
                "display_name",
                "profession_type",
                "age",
                "education",
                "employment",
                "profile_completed",
                "profile_completed_at",
            )
        },
    }


@app.post("/api/v1/auth/password/forgot")
def forgot_password(body: PasswordResetRequest, request: Request, db=Depends(database)):
    email = _validate_email(body.email)
    _consume_auth_attempt(db, request, "password-reset", limit=5)
    if not cfg.smtp_host or not cfg.smtp_from_email:
        raise HTTPException(
            503,
            detail={
                "code": "reset_unavailable",
                "message": "Password reset email is not configured. Contact the administrator.",
            },
        )
    user = _find_email_user(db, email)
    if user and user.get("password_hash"):
        token = token_urlsafe(32)
        now = datetime.now(timezone.utc)
        db.password_reset_tokens.insert_one(
            {
                "_id": sha256(token.encode()).hexdigest(),
                "user_id": user["_id"],
                "created_at": now,
                "expires_at": now + timedelta(minutes=30),
                "used": False,
            }
        )
        try:
            _send_reset_email(email, token)
        except Exception as exc:
            db.password_reset_tokens.delete_one({"_id": sha256(token.encode()).hexdigest()})
            raise HTTPException(
                503,
                detail={
                    "code": "reset_delivery_failed",
                    "message": "Reset email could not be sent. Try again later.",
                },
            ) from exc
    return {"message": "If an account can be reset, a password-reset link has been sent."}


@app.post("/api/v1/auth/password/reset")
def reset_password(body: PasswordReset, request: Request, db=Depends(database)):
    token_hash = sha256(body.token.encode()).hexdigest()
    now = datetime.now(timezone.utc)
    record = db.password_reset_tokens.find_one(
        {"_id": token_hash, "used": False, "expires_at": {"$gt": now}}
    )
    if not record:
        raise HTTPException(
            400,
            detail={
                "code": "invalid_reset_token",
                "message": "This reset link is invalid or expired.",
            },
        )
    db.users.update_one(
        {"_id": record["user_id"]},
        {
            "$set": {"password_hash": _hash_password(body.password), "updated_at": now},
            "$unset": {"must_change_password": ""},
        },
    )
    db.password_reset_tokens.update_one(
        {"_id": token_hash}, {"$set": {"used": True, "used_at": now}}
    )
    db.sessions.delete_many({"user_id": record["user_id"]})
    _auth_audit(db, "auth.password_reset", record["user_id"])
    request.session.clear()
    return {"message": "Password reset. Sign in with your new password."}


def _google_user_login(request: Request, db, claims: dict) -> dict:
    provider_id = str(claims["sub"])
    email = _validate_email(str(claims["email"]))
    user = db.users.find_one({"google_sub": provider_id})
    now = datetime.now(timezone.utc)
    if user is None:
        email_user = _find_email_user(db, email)
        if email_user:
            if (
                email_user.get("admin_bootstrapped")
                and email_user.get("role") == "admin"
                and email_user.get("email_normalized") == email
            ):
                linked = db.users.update_one(
                    {"_id": email_user["_id"], "google_sub": {"$exists": False}},
                    {
                        "$set": {
                            "google_sub": provider_id,
                            "provider_id": provider_id,
                            "email_verified": True,
                            "updated_at": now,
                        },
                        "$addToSet": {"auth_providers": "google"},
                    },
                )
                if linked.modified_count != 1:
                    raise HTTPException(
                        409,
                        detail={
                            "code": "account_link_conflict",
                            "message": "Sign in with your existing account before linking Google.",
                        },
                    )
                user = db.users.find_one({"_id": email_user["_id"]})
            else:
                raise HTTPException(
                    409,
                    detail={
                        "code": "account_link_required",
                        "message": "An account already uses this email. Sign in with that account before linking Google.",
                    },
                )
        else:
            user_id = "google:" + provider_id
            user = {
                "_id": user_id,
                "id": user_id,
                "email": email,
                "email_normalized": email,
                "email_verified": True,
                "first_name": claims.get("given_name", ""),
                "last_name": claims.get("family_name", ""),
                "display_name": claims.get("name", ""),
                "name": claims.get("name", ""),
                "avatar": claims.get("picture"),
                "google_sub": provider_id,
                "provider_id": provider_id,
                "auth_providers": ["google"],
                "role": "user",
                "roles": ["USER"],
                "profile_completed": False,
                "account_status": "active",
                "created_at": now,
                "updated_at": now,
            }
            try:
                db.users.insert_one(user)
            except Exception as exc:
                raise HTTPException(
                    409,
                    detail={
                        "code": "account_link_conflict",
                        "message": "This Google account could not be linked safely.",
                    },
                ) from exc
    if user.get("account_status", "active") != "active":
        raise HTTPException(
            403, detail={"code": "account_disabled", "message": "This account is unavailable."}
        )
    db.users.update_one({"_id": user["_id"]}, {"$set": {"last_login_at": now, "updated_at": now}})
    _start_user_session(request, db, user)
    _auth_audit(db, "auth.google.login", user["_id"])
    return _public_record(user)


@app.post("/api/v1/auth/google")
def google_identity_login(body: GoogleCredential, request: Request, db=Depends(database)):
    if not cfg.google_client_id:
        raise HTTPException(
            503,
            detail={"code": "oauth_unconfigured", "message": "Google sign-in is not configured"},
        )
    try:
        claims = google_id_token.verify_oauth2_token(
            body.credential, google_requests.Request(), cfg.google_client_id
        )
    except Exception as exc:
        raise HTTPException(
            401, detail={"code": "oauth_failed", "message": "Google sign-in could not be verified"}
        ) from exc
    if (
        claims.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}
        or claims.get("email_verified") is not True
        or not claims.get("sub")
        or not claims.get("email")
    ):
        raise HTTPException(
            401,
            detail={
                "code": "oauth_claims_invalid",
                "message": "A verified Google profile is required",
            },
        )
    return {"user": _google_user_login(request, db, claims)}


@app.get("/api/v1/auth/google/login")
async def google_login(request: Request):
    if not cfg.google_client_id or not cfg.google_client_secret:
        raise HTTPException(
            503,
            detail={"code": "oauth_unconfigured", "message": "Google sign-in is not configured"},
        )
    return await request.app.state.oauth.google.authorize_redirect(request, cfg.google_redirect_uri)


@app.get("/api/v1/auth/google/callback")
async def google_callback(request: Request, db=Depends(database)):
    if not cfg.google_client_id or not cfg.google_client_secret:
        raise HTTPException(
            503,
            detail={"code": "oauth_unconfigured", "message": "Google sign-in is not configured"},
        )
    try:
        token = await request.app.state.oauth.google.authorize_access_token(request)
        claims = token.get("userinfo")
    except Exception as exc:
        raise HTTPException(
            401, detail={"code": "oauth_failed", "message": "Google sign-in could not be verified"}
        ) from exc
    if (
        not claims
        or not claims.get("sub")
        or not claims.get("email")
        or claims.get("email_verified") is not True
    ):
        raise HTTPException(
            401,
            detail={
                "code": "oauth_claims_invalid",
                "message": "A verified Google profile is required",
            },
        )
    user = _google_user_login(request, db, claims)
    target = "/admin" if user["role"] == "admin" else "/"
    return RedirectResponse(
        url=f"{cfg.frontend_origin}{target}", status_code=303, headers={"Cache-Control": "no-store"}
    )


@app.post("/api/v1/auth/dev-login")
def dev_login():
    raise HTTPException(404, detail={"code": "not_found", "message": "Not found"})


@app.post("/api/v1/auth/logout")
def logout(request: Request):
    session_token = request.session.get("session_id") if request.session else None
    db = getattr(request.app.state, "db", None)
    if session_token and db is not None:
        session_id = sha256(session_token.encode("utf-8")).hexdigest()
        session = db.sessions.find_one({"_id": session_id}, {"user_id": 1})
        db.sessions.delete_one({"_id": session_id})
        if session and session.get("user_id"):
            _auth_audit(db, "auth.logout", session["user_id"])
    request.session.clear()
    return {"ok": True}


@app.post("/api/v1/analyses/url")
def analyze_url(
    body: URLAnalysisRequest,
    request: Request,
    user=Depends(require_completed_profile),
    db=Depends(database),
):
    try:
        features, factors = extract_features(body.url)
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "invalid_url", "message": str(exc)}) from exc
    now = datetime.now(timezone.utc)
    try:
        probability, version, threshold = request.app.state.inference.url_probability(
            features, body.url
        )
        suspicious_threshold = max(0.0, threshold - 0.2)
        status, label, score = (
            "completed",
            (
                "Likely phishing"
                if probability >= threshold
                else "Suspicious"
                if probability >= suspicious_threshold
                else "Likely legitimate"
            ),
            round(probability * 100, 2),
        )
        versions = {"url": version}
        url_result = {
            "status": "completed",
            "phishing_probability": probability,
            "threshold": threshold,
            "label": label,
            "model_version": version,
            "preprocessing_version": "url-bytes-v2",
        }
    except ModelUnavailable as exc:
        status, label, score, versions = "unavailable", None, None, {}
        factors.append(str(exc))
        url_result = {"status": "unavailable", "risk_factors": [str(exc)]}
    item = {
        "_id": str(uuid4()),
        "owner_id": user["id"],
        "mode": "url",
        "status": status,
        "label": label,
        "risk_score": score,
        "phishing_probability": score / 100 if score is not None else None,
        "url_result": url_result,
        "factors": factors,
        "features": features,
        "model_versions": versions,
        "created_at": now,
    }
    db.scan_history.insert_one(item)
    item["id"] = item.pop("_id")
    item.pop("owner_id")
    item.pop("features")
    return item


async def _validated_screenshot(file: UploadFile) -> tuple[bytes, str]:
    if file.content_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise HTTPException(
            415,
            detail={"code": "unsupported_media", "message": "Upload a PNG, JPEG, or WEBP image"},
        )
    raw = await file.read(cfg.max_upload_mb * 1024 * 1024 + 1)
    if len(raw) > cfg.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            413,
            detail={"code": "file_too_large", "message": "Screenshot exceeds upload size limit"},
        )
    try:
        from PIL import Image, UnidentifiedImageError
        import io

        image = Image.open(io.BytesIO(raw))
        expected_format = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}[
            file.content_type
        ]
        if image.format != expected_format:
            raise ValueError("Image content does not match its declared media type")
        image.verify()
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > 25_000_000 or min(image.size) < 32:
            raise ValueError("Image dimensions are outside the allowed range")
    except (ValueError, OSError, UnidentifiedImageError) as exc:
        raise HTTPException(
            422,
            detail={
                "code": "invalid_image",
                "message": "Image is invalid or dimensions are not allowed",
            },
        ) from exc
    return raw, {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}[
        file.content_type
    ]


def _store_screenshot(raw: bytes, ext: str, content_type: str, user: dict, db) -> str:
    file_id = str(uuid4())
    target = cfg.data_dir / "uploads" / owner_storage_key(user["id"])
    target.mkdir(parents=True, exist_ok=True)
    path = target / (file_id + ext)
    path.write_bytes(raw)
    db.uploaded_files.insert_one(
        {
            "_id": file_id,
            "owner_id": user["id"],
            "path": str(path),
            "content_type": content_type,
            "size": len(raw),
            "created_at": datetime.now(timezone.utc),
        }
    )
    return file_id


@app.post("/api/v1/analyses/screenshot")
async def analyze_screenshot(
    request: Request,
    file: UploadFile = File(...),
    user=Depends(require_completed_profile),
    db=Depends(database),
):
    raw, ext = await _validated_screenshot(file)
    file_id = _store_screenshot(raw, ext, file.content_type or "", user, db)
    now = datetime.now(timezone.utc)
    try:
        probability, version, model_threshold = request.app.state.inference.screenshot_probability(
            raw
        )
        status, label, score, versions = (
            "completed",
            (
                "Likely phishing"
                if probability >= model_threshold
                else "Suspicious"
                if probability >= min(cfg.suspicious_threshold, model_threshold * 0.7)
                else "Likely legitimate"
            ),
            round(probability * 100, 2),
            {"screenshot": version},
        )
        screenshot_result = {
            "status": "completed",
            "phishing_probability": probability,
            "threshold": model_threshold,
            "label": label,
            "model_version": version,
            "preprocessing_version": "rgb-imagenet-resize-v1",
        }
    except ModelUnavailable as exc:
        status, label, score, versions = "unavailable", None, None, {}
        model_note = str(exc)
        screenshot_result = {"status": "unavailable", "risk_factors": [model_note]}
    analysis_id = str(uuid4())
    db.scan_history.insert_one(
        {
            "_id": analysis_id,
            "owner_id": user["id"],
            "mode": "screenshot",
            "status": status,
            "label": label,
            "risk_score": score,
            "phishing_probability": score / 100 if score is not None else None,
            "screenshot_result": screenshot_result,
            "factors": [model_note] if status == "unavailable" else [],
            "model_versions": versions,
            "file_id": file_id,
            "created_at": now,
        }
    )
    return {
        "id": analysis_id,
        "mode": "screenshot",
        "status": status,
        "label": label,
        "risk_score": score,
        "phishing_probability": score / 100 if score is not None else None,
        "screenshot_result": screenshot_result,
        "factors": [model_note] if status == "unavailable" else [],
        "model_versions": versions,
        "created_at": now,
    }


@app.post("/api/v1/analyses/hybrid")
async def analyze_hybrid(
    request: Request,
    url: str = Form(...),
    file: UploadFile = File(...),
    user=Depends(require_completed_profile),
    db=Depends(database),
):
    try:
        features, url_factors = extract_features(url)
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "invalid_url", "message": str(exc)}) from exc
    raw, ext = await _validated_screenshot(file)
    file_id = _store_screenshot(raw, ext, file.content_type or "", user, db)
    now = datetime.now(timezone.utc)
    url_result, screenshot_result, versions = None, None, {}
    factors = list(url_factors)
    probabilities = {}
    try:
        probability, version, threshold = request.app.state.inference.url_probability(features, url)
        probabilities["url"] = probability
        versions["url"] = version
        url_result = {
            "status": "completed",
            "phishing_probability": probability,
            "threshold": threshold,
            "risk_factors": url_factors,
            "model_version": version,
        }
    except ModelUnavailable as exc:
        url_result = {"status": "unavailable", "risk_factors": [str(exc)]}
        factors.append(str(exc))
    try:
        probability, version, screenshot_threshold = (
            request.app.state.inference.screenshot_probability(raw)
        )
        probabilities["screenshot"] = probability
        versions["screenshot"] = version
        screenshot_result = {
            "status": "completed",
            "phishing_probability": probability,
            "threshold": screenshot_threshold,
            "model_version": version,
        }
    except ModelUnavailable as exc:
        screenshot_result = {"status": "unavailable", "risk_factors": [str(exc)]}
        factors.append(str(exc))
    fusion = None
    combined, label, contributions = None, None, {}
    if len(probabilities) == 2:
        fusion = request.app.state.inference.fuse_probabilities(
            probabilities["url"], probabilities["screenshot"]
        )
        if fusion.get("status") == "fused":
            combined = float(fusion["probability"])
            decision_threshold = float(fusion["threshold"])
            lower_threshold = max(0.0, decision_threshold - 0.2)
            label = (
                "Likely phishing"
                if combined >= decision_threshold
                else "Suspicious"
                if combined >= lower_threshold
                else "Likely legitimate"
            )
            weight = float(fusion["w_url"])
            contributions = {
                "url": weight * probabilities["url"],
                "screenshot": (1.0 - weight) * probabilities["screenshot"],
            }
    elif probabilities:
        fusion = {
            "status": "partial",
            "probability": None,
            "label": None,
            "note": "Fusion requires both active models; component results are shown separately.",
        }
    else:
        fusion = {
            "status": "unavailable",
            "probability": None,
            "label": None,
            "note": "Neither required model is available; no prediction was generated.",
        }
    if fusion and fusion.get("status") == "unmeasured":
        factors.append(fusion.get("note", "Hybrid fusion has not been validated."))
    status = (
        "completed"
        if fusion and fusion.get("status") == "fused"
        else "partial"
        if probabilities
        else "unavailable"
    )
    analysis_id = str(uuid4())
    db.scan_history.insert_one(
        {
            "_id": analysis_id,
            "owner_id": user["id"],
            "mode": "hybrid",
            "status": status,
            "label": label,
            "risk_score": round(combined * 100, 2) if combined is not None else None,
            "url_result": url_result,
            "screenshot_result": screenshot_result,
            "component_contributions": contributions,
            "fusion": fusion,
            "factors": factors,
            "features": features,
            "model_versions": versions,
            "file_id": file_id,
            "created_at": now,
        }
    )
    return {
        "id": analysis_id,
        "mode": "hybrid",
        "status": status,
        "label": label,
        "risk_score": round(combined * 100, 2) if combined is not None else None,
        "url_result": url_result,
        "screenshot_result": screenshot_result,
        "component_contributions": contributions,
        "fusion": fusion,
        "factors": factors,
        "model_versions": versions,
        "created_at": now,
    }


@app.get("/api/v1/analyses")
def history(
    request: Request,
    limit: int = 20,
    skip: int = 0,
    user=Depends(require_completed_profile),
    db=Depends(database),
):
    if not 1 <= limit <= 100 or skip < 0:
        raise HTTPException(
            422, detail={"code": "invalid_pagination", "message": "Invalid page size or offset"}
        )
    rows = list(
        db.scan_history.find({"owner_id": user["id"]})
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
    )
    for row in rows:
        row["id"] = row.pop("_id")
        row.pop("owner_id", None)
        row.pop("file_id", None)
    return {
        "items": rows,
        "total": db.scan_history.count_documents({"owner_id": user["id"]}),
        "limit": limit,
        "skip": skip,
    }


@app.post("/api/v1/datasets/upload")
async def dataset_upload(
    file: UploadFile = File(...),
    name: str = "",
    dataset_type: str = "url",
    user=Depends(require_roles("ADMIN")),
    db=Depends(database),
):
    if dataset_type not in {"url", "screenshot", "hybrid"}:
        raise HTTPException(
            422, detail={"code": "invalid_dataset_type", "message": "Unsupported dataset type"}
        )
    suffix = Path(file.filename or "").suffix.lower()
    allowed = {".csv", ".xlsx", ".json", ".jsonl", ".zip"}
    if suffix not in allowed:
        raise HTTPException(
            415,
            detail={
                "code": "unsupported_dataset",
                "message": "Supported formats: CSV, XLSX, JSON, JSONL, ZIP",
            },
        )
    raw = await file.read(cfg.max_upload_mb * 1024 * 1024 + 1)
    if not raw or len(raw) > cfg.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            413,
            detail={
                "code": "file_too_large",
                "message": "Dataset is empty or exceeds the configured size limit",
            },
        )
    dataset_id = str(uuid4())
    directory = cfg.data_dir / "datasets" / owner_storage_key(user["id"])
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / (dataset_id + suffix)
    destination.write_bytes(raw)
    record = {
        "_id": dataset_id,
        "owner_id": user["id"],
        "name": name[:120] or Path(file.filename or "dataset").stem,
        "dataset_type": dataset_type,
        "filename": Path(file.filename or "dataset").name,
        "format": suffix[1:],
        "size": len(raw),
        "storage_ref": str(destination),
        "status": "uploaded",
        "created_at": datetime.now(timezone.utc),
    }
    db.datasets.insert_one(record)
    return {
        "id": dataset_id,
        "name": record["name"],
        "dataset_type": dataset_type,
        "format": record["format"],
        "size": len(raw),
        "status": "uploaded",
        "created_at": record["created_at"],
    }


@app.get("/api/v1/datasets")
def list_datasets(user=Depends(require_completed_profile), db=Depends(database)):
    query = {} if "ADMIN" in user.get("roles", []) else {"owner_id": user["id"]}
    items = [
        {
            "id": d["_id"],
            "name": d["name"],
            "dataset_type": d["dataset_type"],
            "format": d["format"],
            "size": d["size"],
            "status": d["status"],
            "created_at": d["created_at"],
        }
        for d in db.datasets.find(query).sort("created_at", -1).limit(100)
    ]
    return {"items": items}


@app.get("/api/v1/datasets/{dataset_id}/preview")
def dataset_preview(dataset_id: str, user=Depends(require_completed_profile), db=Depends(database)):
    query = {"_id": dataset_id}
    if "ADMIN" not in user.get("roles", []):
        query["owner_id"] = user["id"]
    record = db.datasets.find_one(query)
    if not record:
        raise HTTPException(404, detail={"code": "not_found", "message": "Dataset not found"})
    path = Path(record["storage_ref"])
    try:
        if record.get("validation_status") == "approved" and record.get("validation"):
            report = record["validation"]
        else:
            report = inspect_dataset(
                path.name,
                path.read_bytes(),
                max_rows=250_000,
                max_archive_unpacked_mb=cfg.max_archive_unpacked_mb,
            )
    except Exception as exc:
        raise HTTPException(
            422,
            detail={"code": "dataset_invalid", "message": "Dataset could not be safely inspected"},
        ) from exc
    db.datasets.update_one(
        {"_id": dataset_id},
        {
            "$set": {
                "validation": report,
                "status": "validated" if "row_count" in report else "inspected",
            }
        },
    )
    return {
        "id": dataset_id,
        "name": record["name"],
        "dataset_type": record["dataset_type"],
        "validation": report,
    }


@app.post("/api/v1/datasets/{dataset_id}/validate")
def validate_url_dataset(
    dataset_id: str,
    body: DatasetImport,
    user=Depends(require_roles("ADMIN")),
    db=Depends(database),
):
    record = db.datasets.find_one({"_id": dataset_id, "owner_id": user["id"]})
    if not record or record["dataset_type"] != "url":
        raise HTTPException(
            404, detail={"code": "dataset_not_found", "message": "URL dataset not found"}
        )
    if body.dataset_type != "url" or record["format"] != "csv" or not body.url_column:
        raise HTTPException(
            422,
            detail={
                "code": "unsupported_training_data",
                "message": "URL training currently requires CSV with explicit URL and label columns",
            },
        )
    try:
        frame = pd.read_csv(record["storage_ref"], nrows=250_001)
        if len(frame) > 250_000:
            raise ValueError("Row limit exceeds 250000")
        if body.url_column not in frame or body.label_column not in frame:
            raise ValueError("Selected columns were not found")
        if body.phishing_label == body.legitimate_label:
            raise ValueError("Phishing and legitimate labels must differ")
        values = set(frame[body.label_column].dropna().astype(str))
        if not {body.phishing_label, body.legitimate_label}.issubset(values):
            raise ValueError("Both explicitly mapped labels must occur in the dataset")
        labels = frame[body.label_column].astype(str)
        mapped = frame[labels.isin({body.phishing_label, body.legitimate_label})]
        class_distribution = {
            str(k): int(v) for k, v in mapped[body.label_column].astype(str).value_counts().items()
        }
        if mapped[body.url_column].isna().any():
            raise ValueError("URL column contains missing values in labeled rows")
        valid_rows, domains, invalid_rows = 0, set(), 0
        for raw_url in mapped[body.url_column].astype(str):
            try:
                extract_features(raw_url)
                domains.add(registered_domain(raw_url))
                valid_rows += 1
            except ValueError:
                invalid_rows += 1
        report = {
            "row_count": int(len(frame)),
            "accepted_rows": int(len(mapped)),
            "duplicate_urls": int(
                mapped[body.url_column].astype(str).str.lower().duplicated().sum()
            ),
            "class_distribution": class_distribution,
            "valid_url_rows": valid_rows,
            "invalid_url_rows": invalid_rows,
            "distinct_registered_domains": len(domains),
        }
        if valid_rows < 50 or len(domains) < 5:
            raise ValueError("Need at least 50 valid URLs across 5 registered domains")
    except (OSError, ValueError, UnicodeError) as exc:
        raise HTTPException(
            422, detail={"code": "dataset_invalid", "message": str(exc)[:240]}
        ) from exc
    mapping = {
        "url_column": body.url_column,
        "label_column": body.label_column,
        "phishing_label": body.phishing_label,
        "legitimate_label": body.legitimate_label,
    }
    db.datasets.update_one(
        {"_id": dataset_id},
        {
            "$set": {
                "name": body.name,
                "description": body.description,
                "label_mapping": mapping,
                "validation": report,
                "validation_status": "approved",
                "status": "approved",
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    return {
        "id": dataset_id,
        "validation_status": "approved",
        "label_mapping": mapping,
        "validation": report,
    }


@app.post("/api/v1/training/jobs", status_code=202)
def create_training_job(
    body: URLTrainingRequest, user=Depends(require_roles("ADMIN")), db=Depends(database)
):
    dataset = db.datasets.find_one(
        {"_id": body.dataset_id, "dataset_type": "url", "validation_status": "approved"}
    )
    if not dataset or "label_mapping" not in dataset:
        raise HTTPException(
            422,
            detail={
                "code": "dataset_not_approved",
                "message": "Select a validated URL dataset with explicit label mapping",
            },
        )
    job_id = str(uuid4())
    now = datetime.now(timezone.utc)
    job = {
        "_id": job_id,
        "job_type": "url-xgboost",
        "status": "queued",
        "progress": 0.0,
        "owner_id": user["id"],
        "dataset_id": body.dataset_id,
        "config": {
            "n_estimators": body.n_estimators,
            "max_depth": body.max_depth,
            "learning_rate": body.learning_rate,
            "random_seed": body.random_seed,
        },
        "logs": [{"at": now, "message": "Training job queued."}],
        "created_at": now,
        "updated_at": now,
    }
    db.training_jobs.insert_one(job)
    return {"id": job_id, "status": "queued", "created_at": now}


@app.get("/api/v1/training/jobs")
def list_training_jobs(user=Depends(require_roles("ADMIN")), db=Depends(database)):
    items = [
        {
            "id": j["_id"],
            "job_type": j["job_type"],
            "status": j["status"],
            "progress": j.get("progress", 0),
            "dataset_id": j["dataset_id"],
            "metrics": j.get("metrics"),
            "created_at": j["created_at"],
        }
        for j in db.training_jobs.find().sort("created_at", -1).limit(100)
    ]
    return {"items": items}


@app.get("/api/v1/training/jobs/{job_id}")
def training_job_detail(job_id: str, user=Depends(require_roles("ADMIN")), db=Depends(database)):
    job = db.training_jobs.find_one({"_id": job_id})
    if not job:
        raise HTTPException(404, detail={"code": "not_found", "message": "Training job not found"})
    return {
        "id": job["_id"],
        "status": job["status"],
        "progress": job.get("progress", 0),
        "metrics": job.get("metrics"),
        "logs": job.get("logs", []),
        "failure_code": job.get("failure_code"),
        "model_version_id": job.get("model_version_id"),
    }


@app.post("/api/v1/training/jobs/{job_id}/cancel")
def cancel_training_job(job_id: str, user=Depends(require_roles("ADMIN")), db=Depends(database)):
    result = db.training_jobs.update_one(
        {"_id": job_id, "status": "queued"},
        {"$set": {"status": "cancelled", "updated_at": datetime.now(timezone.utc)}},
    )
    if result.matched_count == 0:
        result = db.training_jobs.update_one(
            {"_id": job_id, "status": "running"},
            {"$set": {"cancel_requested": True, "updated_at": datetime.now(timezone.utc)}},
        )
    if result.matched_count == 0:
        raise HTTPException(
            409,
            detail={
                "code": "not_cancellable",
                "message": "Job does not exist or is already finished",
            },
        )
    return {"id": job_id, "cancellation_requested": True}


@app.get("/api/v1/models")
def model_registry(user=Depends(require_roles("ADMIN")), db=Depends(database)):
    return {
        "items": [
            {
                "id": m["_id"],
                "model_type": m["model_type"],
                "status": m["status"],
                "dataset_id": m["dataset_id"],
                "metrics": m["metrics"],
                "created_at": m["created_at"],
            }
            for m in db.model_registry.find().sort("created_at", -1).limit(100)
        ]
    }


def _activate_url_model(model_id: str, user: dict, db):
    candidate = db.model_registry.find_one(
        {"_id": model_id, "model_type": "url-xgboost", "status": {"$in": ["candidate", "archived"]}}
    )
    if not candidate:
        raise HTTPException(
            404,
            detail={"code": "model_not_found", "message": "Compatible candidate model not found"},
        )
    candidate_root = (cfg.url_model_path.parent / "candidates").resolve()
    source = Path(candidate["artifact_ref"]).resolve()
    if not source.is_relative_to(candidate_root):
        raise HTTPException(
            422,
            detail={"code": "invalid_artifact", "message": "Model artifact location is invalid"},
        )
    manifest_path, model_path = source / "manifest.json", source / "model.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (
            manifest.get("model_id") != model_id
            or manifest.get("preprocessing_version") != "url-static-v1"
        ):
            raise ValueError("Manifest does not match the candidate")
        expected = {
            "url_length",
            "host_length",
            "dot_count",
            "hyphen_count",
            "digit_count",
            "subdomain_count",
            "has_ip",
            "has_at",
            "uses_https",
            "is_shortener",
            "suspicious_word_count",
            "entropy",
            "path_length",
            "query_length",
        }
        if (
            set(manifest.get("feature_names", [])) != expected
            or not 0 <= float(manifest["threshold"]) <= 1
        ):
            raise ValueError("Feature schema or threshold is incompatible")
        from xgboost import XGBClassifier

        model = XGBClassifier()
        model.load_model(str(model_path))
        if set(model.get_booster().feature_names or []) != expected:
            raise ValueError("Model feature schema is incompatible")
    except Exception as exc:
        raise HTTPException(
            422,
            detail={
                "code": "invalid_artifact",
                "message": "Model artifact failed compatibility checks",
            },
        ) from exc
    cfg.url_model_path.mkdir(parents=True, exist_ok=True)
    active_path = cfg.url_model_path / "model.json"
    active_manifest = cfg.url_model_path / "manifest.json"
    if active_path.exists() and not db.model_registry.find_one(
        {"status": "active", "model_type": "url-xgboost"}
    ):
        backup = (
            cfg.url_model_path.parent
            / "backups"
            / ("unregistered-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        )
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(active_path, backup / "model.json")
        if active_manifest.exists():
            shutil.copy2(active_manifest, backup / "manifest.json")
    tmp_model, tmp_manifest = (
        active_path.with_suffix(".json.tmp"),
        active_manifest.with_suffix(".json.tmp"),
    )
    shutil.copy2(model_path, tmp_model)
    shutil.copy2(manifest_path, tmp_manifest)
    os.replace(tmp_model, active_path)
    os.replace(tmp_manifest, active_manifest)
    now = datetime.now(timezone.utc)
    db.model_registry.update_many(
        {"model_type": "url-xgboost", "status": "active"}, {"$set": {"status": "archived"}}
    )
    db.model_registry.update_one(
        {"_id": model_id},
        {"$set": {"status": "active", "activated_at": now, "activated_by": user["id"]}},
    )
    db.audit_logs.insert_one(
        {
            "actor_id": user["id"],
            "action": "model.activate",
            "target_id": model_id,
            "created_at": now,
        }
    )
    return {"id": model_id, "status": "active", "activated_at": now}


def _activate_bilstm_model(model_id: str, user: dict, db):
    candidate = db.model_registry.find_one(
        {"_id": model_id, "model_type": "url-bilstm", "status": {"$in": ["candidate", "archived"]}}
    )
    if not candidate:
        raise HTTPException(
            404, detail={"code": "model_not_found", "message": "BiLSTM candidate not found"}
        )
    candidate_root = (cfg.url_model_path.parent / "candidates").resolve()
    source = Path(candidate["artifact_ref"]).resolve()
    if not source.is_relative_to(candidate_root):
        raise HTTPException(
            422,
            detail={"code": "invalid_artifact", "message": "Model artifact location is invalid"},
        )
    manifest_path, weights_path = source / "manifest.json", source / "model.pt"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (
            manifest.get("model_id") != model_id
            or manifest.get("model_type") != "url-bilstm"
            or manifest.get("encoding_version") != "url-bytes-v2"
            or int(manifest.get("max_len", 0)) != 200
            or not 0 <= float(manifest["threshold"]) <= 1
        ):
            raise ValueError("BiLSTM manifest is incompatible")
        import torch
        from ml.models.url_bilstm import URLBiLSTM

        model = URLBiLSTM()
        model.load_state_dict(
            torch.load(weights_path, map_location="cpu", weights_only=True), strict=True
        )
        model.eval()
    except Exception as exc:
        raise HTTPException(
            422,
            detail={
                "code": "invalid_artifact",
                "message": "BiLSTM artifact failed compatibility checks",
            },
        ) from exc
    active_dir = cfg.url_model_path.parent / "bilstm"
    active_dir.mkdir(parents=True, exist_ok=True)
    active_weights, active_manifest = active_dir / "model.pt", active_dir / "manifest.json"
    manifest["status"] = "active"
    tmp_weights, tmp_manifest = active_dir / "model.pt.tmp", active_dir / "manifest.json.tmp"
    shutil.copy2(weights_path, tmp_weights)
    tmp_manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(tmp_weights, active_weights)
    os.replace(tmp_manifest, active_manifest)
    now = datetime.now(timezone.utc)
    db.model_registry.update_many(
        {"model_type": "url-bilstm", "status": "active"}, {"$set": {"status": "archived"}}
    )
    db.model_registry.update_one(
        {"_id": model_id},
        {"$set": {"status": "active", "activated_at": now, "activated_by": user["id"]}},
    )
    db.audit_logs.insert_one(
        {
            "actor_id": user["id"],
            "action": "model.activate.url-bilstm",
            "target_id": model_id,
            "created_at": now,
        }
    )
    return {"id": model_id, "status": "active", "activated_at": now}


def _activate_densenet_model(model_id: str, user: dict, db):
    candidate = db.model_registry.find_one(
        {
            "_id": model_id,
            "model_type": "screenshot-densenet121",
            "status": {"$in": ["candidate", "archived"]},
        }
    )
    if not candidate:
        raise HTTPException(
            404, detail={"code": "model_not_found", "message": "DenseNet121 candidate not found"}
        )
    candidate_root = (cfg.screenshot_model_path.parent / "candidates").resolve()
    source = Path(candidate["artifact_ref"]).resolve()
    if not source.is_relative_to(candidate_root):
        raise HTTPException(
            422,
            detail={"code": "invalid_artifact", "message": "Model artifact location is invalid"},
        )
    manifest_path, weights_path = source / "manifest.json", source / "model.pt"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (
            manifest.get("model_id") != model_id
            or manifest.get("model_type") != "screenshot-densenet121"
            or manifest.get("architecture") != "densenet121"
            or manifest.get("preprocessing_version") != "rgb-imagenet-resize-v1"
            or manifest.get("class_order") != ["legitimate", "phishing"]
            or not 96 <= int(manifest.get("input_size", 0)) <= 512
            or not 0 <= float(manifest["threshold"]) <= 1
        ):
            raise ValueError("DenseNet121 manifest is incompatible")
        import torch
        from ml.models.screenshot_densenet import build_densenet121

        model = build_densenet121(pretrained=False)
        model.load_state_dict(
            torch.load(weights_path, map_location="cpu", weights_only=True), strict=True
        )
        model.eval()
    except Exception as exc:
        raise HTTPException(
            422,
            detail={
                "code": "invalid_artifact",
                "message": "DenseNet121 artifact failed compatibility checks",
            },
        ) from exc
    active_dir = cfg.screenshot_model_path.parent / "densenet121"
    active_dir.mkdir(parents=True, exist_ok=True)
    active_weights, active_manifest = active_dir / "model.pt", active_dir / "manifest.json"
    manifest["status"] = "active"
    tmp_weights, tmp_manifest = active_dir / "model.pt.tmp", active_dir / "manifest.json.tmp"
    shutil.copy2(weights_path, tmp_weights)
    tmp_manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(tmp_weights, active_weights)
    os.replace(tmp_manifest, active_manifest)
    now = datetime.now(timezone.utc)
    db.model_registry.update_many(
        {"model_type": "screenshot-densenet121", "status": "active"},
        {"$set": {"status": "archived"}},
    )
    db.model_registry.update_one(
        {"_id": model_id},
        {"$set": {"status": "active", "activated_at": now, "activated_by": user["id"]}},
    )
    db.audit_logs.insert_one(
        {
            "actor_id": user["id"],
            "action": "model.activate.screenshot-densenet121",
            "target_id": model_id,
            "created_at": now,
        }
    )
    return {"id": model_id, "status": "active", "activated_at": now}


def _activate_screenshot_model(model_id: str, user: dict, db):
    candidate = db.model_registry.find_one(
        {
            "_id": model_id,
            "model_type": {"$in": ["screenshot-densenet121", "screenshot-mobilenetv2"]},
            "status": {"$in": ["candidate", "archived"]},
        }
    )
    if not candidate:
        raise HTTPException(
            404,
            detail={
                "code": "model_not_found",
                "message": "Compatible screenshot candidate not found",
            },
        )
    candidate_root = (cfg.screenshot_model_path.parent / "candidates").resolve()
    source = Path(candidate["artifact_ref"]).resolve()
    if not source.is_relative_to(candidate_root):
        raise HTTPException(
            422,
            detail={"code": "invalid_artifact", "message": "Model artifact location is invalid"},
        )
    manifest_path, model_path = source / "manifest.json", source / "model.pt"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        classes = manifest.get("class_order")
        hidden_size = int(manifest.get("classifier_hidden_size", 0))
        threshold = float(manifest["threshold"])
        model_type = candidate["model_type"]
        preprocessing_version = (
            "rgb-letterbox-mobilenetv2-v1"
            if model_type == "screenshot-mobilenetv2"
            else "rgb-letterbox-imagenet-v1"
        )
        if (
            manifest.get("model_id") != model_id
            or manifest.get("model_type") != model_type
            or manifest.get("preprocessing_version") != preprocessing_version
            or classes != ["legitimate", "phishing"]
            or not 96 <= int(manifest.get("input_size", 0)) <= 512
            or not 0 <= threshold <= 1
        ):
            raise ValueError("Screenshot manifest is incompatible")
        import torch

        if model_type == "screenshot-mobilenetv2":
            from app.services.neural_models import build_screenshot_mobilenetv2

            model = build_screenshot_mobilenetv2()
        else:
            from app.services.neural_models import build_screenshot_densenet

            model = build_screenshot_densenet(
                num_classes=len(classes), classifier_hidden_size=hidden_size
            )
        state = torch.load(model_path, map_location="cpu", weights_only=True)
        model.load_state_dict(state, strict=True)
        model.eval()
    except Exception as exc:
        raise HTTPException(
            422,
            detail={
                "code": "invalid_artifact",
                "message": "Screenshot model failed compatibility checks",
            },
        ) from exc
    cfg.screenshot_model_path.mkdir(parents=True, exist_ok=True)
    active_path = cfg.screenshot_model_path / "model.pt"
    active_manifest = cfg.screenshot_model_path / "manifest.json"
    if active_path.exists() and not db.model_registry.find_one(
        {"status": "active", "model_type": "screenshot-densenet121"}
    ):
        backup = (
            cfg.screenshot_model_path.parent
            / "backups"
            / ("unregistered-screenshot-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        )
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(active_path, backup / "model.pt")
        if active_manifest.exists():
            shutil.copy2(active_manifest, backup / "manifest.json")
    tmp_model = active_path.with_suffix(".pt.tmp")
    tmp_manifest = active_manifest.with_suffix(".json.tmp")
    shutil.copy2(model_path, tmp_model)
    shutil.copy2(manifest_path, tmp_manifest)
    os.replace(tmp_model, active_path)
    os.replace(tmp_manifest, active_manifest)
    now = datetime.now(timezone.utc)
    db.model_registry.update_many(
        {"model_type": model_type, "status": "active"},
        {"$set": {"status": "archived"}},
    )
    db.model_registry.update_one(
        {"_id": model_id},
        {"$set": {"status": "active", "activated_at": now, "activated_by": user["id"]}},
    )
    db.audit_logs.insert_one(
        {
            "actor_id": user["id"],
            "action": f"model.{model_type}.activate",
            "target_id": model_id,
            "created_at": now,
        }
    )
    return {"id": model_id, "status": "active", "activated_at": now}


@app.post("/api/v1/models/{model_id}/activate")
def activate_model(
    model_id: str, request: Request, user=Depends(require_roles("ADMIN")), db=Depends(database)
):
    model = db.model_registry.find_one({"_id": model_id}, {"model_type": 1})
    if model and model.get("model_type") == "url-bilstm":
        result = _activate_bilstm_model(model_id, user, db)
        request.app.state.inference.registry._cache.pop("bilstm", None)
        return result
    if model and model.get("model_type") == "screenshot-densenet121":
        result = _activate_densenet_model(model_id, user, db)
        request.app.state.inference.registry._cache.pop("densenet121", None)
        request.app.state.inference.registry._cache.pop("densenet", None)
        return result
    if model and model.get("model_type") == "screenshot-mobilenetv2":
        return _activate_screenshot_model(model_id, user, db)
    if model and model.get("model_type") == "url-xgboost":
        return _activate_url_model(model_id, user, db)
    raise HTTPException(
        404, detail={"code": "model_not_found", "message": "Compatible candidate model not found"}
    )


@app.post("/api/v1/models/{model_id}/rollback")
def rollback_model(model_id: str, user=Depends(require_roles("ADMIN")), db=Depends(database)):
    model = db.model_registry.find_one({"_id": model_id}, {"model_type": 1})
    if model and model.get("model_type") == "url-bilstm":
        result = _activate_bilstm_model(model_id, user, db)
    elif model and model.get("model_type") == "screenshot-densenet121":
        result = _activate_densenet_model(model_id, user, db)
    elif model and model.get("model_type") == "screenshot-mobilenetv2":
        result = _activate_screenshot_model(model_id, user, db)
    elif model and model.get("model_type") == "url-xgboost":
        result = _activate_url_model(model_id, user, db)
    else:
        raise HTTPException(
            404, detail={"code": "model_not_found", "message": "Compatible model version not found"}
        )
    db.audit_logs.insert_one(
        {
            "actor_id": user["id"],
            "action": "model.rollback",
            "target_id": model_id,
            "created_at": datetime.now(timezone.utc),
        }
    )
    return result


@app.post("/api/v1/feedback")
def submit_feedback(
    body: FeedbackSubmission, user=Depends(require_completed_profile), db=Depends(database)
):
    reported_host = None
    if body.reported_url:
        submitted_url = body.reported_url.strip()
        try:
            extract_features(submitted_url)
            parsed = urlsplit(
                submitted_url if "://" in submitted_url else "https://" + submitted_url
            )
            reported_host = (parsed.hostname or "").lower()
            if not reported_host:
                raise ValueError("Website URL has no hostname")
        except ValueError as exc:
            raise HTTPException(
                422, detail={"code": "invalid_url", "message": "Enter a valid HTTP or HTTPS URL"}
            ) from exc
    now = datetime.now(timezone.utc)
    feedback_id = str(uuid4())
    db.feedback.insert_one(
        {
            "_id": feedback_id,
            "owner_id": user["id"],
            "rating": body.rating,
            "experience": body.experience.strip(),
            "reported_host": reported_host,
            "status": "pending",
            "created_at": now,
        }
    )
    return {"id": feedback_id, "status": "pending", "created_at": now}


@app.get("/api/v1/feedback")
def public_feedback(q: str = "", limit: int = 20, skip: int = 0, db=Depends(database)):
    if not 1 <= limit <= 50 or skip < 0 or len(q) > 100:
        raise HTTPException(
            422, detail={"code": "invalid_query", "message": "Invalid search or pagination values"}
        )
    query: dict = {"status": "approved"}
    if q.strip():
        query["experience"] = {"$regex": re.escape(q.strip()), "$options": "i"}
    rows = db.feedback.find(query, {"owner_id": 0}).sort("created_at", -1).skip(skip).limit(limit)
    return {
        "items": [
            {
                "id": row["_id"],
                "rating": row["rating"],
                "experience": row["experience"],
                "reported_host": row.get("reported_host"),
                "likes_count": db.feedback_likes.count_documents({"feedback_id": row["_id"]}),
                "created_at": row["created_at"],
            }
            for row in rows
        ],
        "limit": limit,
        "skip": skip,
    }


@app.post("/api/v1/feedback/{feedback_id}/like")
def like_feedback(feedback_id: str, user=Depends(require_completed_profile), db=Depends(database)):
    feedback = db.feedback.find_one({"_id": feedback_id, "status": "approved"}, {"_id": 1})
    if not feedback:
        raise HTTPException(
            404, detail={"code": "feedback_not_found", "message": "Approved feedback not found"}
        )
    db.feedback_likes.update_one(
        {"feedback_id": feedback_id, "owner_id": user["id"]},
        {
            "$setOnInsert": {
                "_id": str(uuid4()),
                "feedback_id": feedback_id,
                "owner_id": user["id"],
                "created_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )
    return {
        "feedback_id": feedback_id,
        "liked": True,
        "likes_count": db.feedback_likes.count_documents({"feedback_id": feedback_id}),
    }


@app.delete("/api/v1/feedback/{feedback_id}/like")
def unlike_feedback(
    feedback_id: str, user=Depends(require_completed_profile), db=Depends(database)
):
    db.feedback_likes.delete_one({"feedback_id": feedback_id, "owner_id": user["id"]})
    return {
        "feedback_id": feedback_id,
        "liked": False,
        "likes_count": db.feedback_likes.count_documents({"feedback_id": feedback_id}),
    }


@app.get("/api/v1/admin/moderation/feedback")
def pending_feedback(user=Depends(require_roles("ADMIN")), db=Depends(database)):
    rows = db.feedback.find({"status": "pending"}, {"owner_id": 0}).sort("created_at", 1).limit(100)
    return {"items": [{"id": row.pop("_id"), **row} for row in rows]}


@app.post("/api/v1/admin/moderation/feedback/{feedback_id}")
def moderate_feedback(
    feedback_id: str,
    body: FeedbackModeration,
    user=Depends(require_roles("ADMIN")),
    db=Depends(database),
):
    now = datetime.now(timezone.utc)
    result = db.feedback.update_one(
        {"_id": feedback_id, "status": "pending"},
        {"$set": {"status": body.status, "moderated_at": now, "moderated_by": user["id"]}},
    )
    if result.modified_count != 1:
        raise HTTPException(
            404, detail={"code": "feedback_not_found", "message": "Pending feedback not found"}
        )
    db.audit_logs.insert_one(
        {
            "actor_id": user["id"],
            "action": f"feedback.{body.status}",
            "target_id": feedback_id,
            "created_at": now,
        }
    )
    return {"id": feedback_id, "status": body.status, "moderated_at": now}


@app.get("/api/v1/admin/metrics")
def admin_metrics(user=Depends(require_roles("ADMIN")), db=Depends(database)):
    return {
        "users": db.users.count_documents({}),
        "analyses": db.scan_history.count_documents({}),
        "datasets": db.datasets.count_documents({}),
        "training_jobs": db.training_jobs.count_documents({}),
        "models": db.model_registry.count_documents({}),
    }


@app.exception_handler(Exception)
async def safe_error(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={
            "detail": {"code": "internal_error", "message": "The request could not be completed"}
        },
    )
