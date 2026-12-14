from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app, _verify_password


def test_email_registration_profile_completion_and_role_isolation():
    email = f"auth-{uuid4().hex}@example.test"
    with TestClient(app) as client:
        db = client.app.state.db
        if db is None:
            raise AssertionError("MongoDB must be running for authentication integration tests")
        try:
            created = client.post(
                "/api/v1/auth/register",
                json={"email": email, "name": "Fixture User", "password": "pass123", "confirm_password": "pass123", "role": "admin"},
            )
            assert created.status_code == 200, created.text
            assert "user" not in created.json()
            record = db.users.find_one({"email_normalized": email})
            assert record and record["role"] == "user"
            assert record["password_hash"].startswith("$argon2id$")
            assert _verify_password("pass123", record["password_hash"])
            assert "pass123" not in str(record)
            assert created.json()["message"].startswith("Account created successfully")
            assert client.get("/api/v1/auth/me").json()["user"] is None
            mismatch = client.post("/api/v1/auth/register", json={"email": email, "name": "Fixture User", "password": "pass123", "confirm_password": "pass124"})
            assert mismatch.status_code == 422
            assert client.post("/api/v1/auth/password/login", json={"email": email, "password": "pass123"}).status_code == 200
            assert client.get("/api/v1/analyses").status_code == 428

            profile = client.post("/api/v1/auth/complete-profile", json={
                "first_name": "Fixture", "last_name": "User", "display_name": "Fixture User",
                "profession_type": "student", "age": 20, "college": "Example University",
                "course": "Data Science", "role": "admin",
            })
            assert profile.status_code == 200, profile.text
            assert profile.json()["user"]["profile_completed"] is True
            stored = db.users.find_one({"email_normalized": email})
            assert stored["role"] == "user"
            assert stored["education"] == {"institution": "Example University", "degree": "Data Science"}
            assert client.get("/api/v1/auth/me").json()["user"]["profile_completed"] is True
            assert client.get("/api/v1/admin/metrics").status_code == 403

            client.post("/api/v1/auth/logout")
            assert client.get("/api/v1/auth/me").json()["user"] is None
            assert client.get("/api/v1/analyses").status_code == 401
            duplicate = client.post("/api/v1/auth/register", json={"email": email, "name": "Dup", "password": "pass123", "confirm_password": "pass123"})
            assert duplicate.status_code == 409
            bad = client.post("/api/v1/auth/password/login", json={"email": email, "password": "wrong-password"})
            assert bad.status_code == 401
            signed = client.post("/api/v1/auth/password/login", json={"email": email, "password": "pass123"})
            assert signed.status_code == 200
            assert client.get("/api/v1/auth/me").json()["user"]["role"] == "user"
            assert client.get("/api/v1/analyses").status_code == 200
            assert client.get("/api/v1/admin/metrics").status_code == 403
        finally:
            record = db.users.find_one({"email_normalized": email})
            if record:
                db.sessions.delete_many({"user_id": record["_id"]})
                db.scan_history.delete_many({"owner_id": record["_id"]})
                db.audit_logs.delete_many({"actor_id": record["_id"]})
                db.users.delete_one({"_id": record["_id"]})


def test_google_signin_fails_transparently_without_oauth_configuration():
    with TestClient(app) as client:
        if client.app.state.db is None:
            raise AssertionError("MongoDB must be running for auth tests")
        response = client.post("/api/v1/auth/google", json={"credential": "x" * 40})
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "oauth_unconfigured"
