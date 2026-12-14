from fastapi.testclient import TestClient

from app.main import app


def test_protected_api_rejects_unauthenticated_requests():
    with TestClient(app) as client:
        response = client.get("/api/v1/admin/metrics")
        assert response.status_code == 401
        response = client.get("/api/v1/auth/profile")
        assert response.status_code == 401


def test_development_mock_login_is_not_a_privilege_path():
    with TestClient(app) as client:
        response = client.post("/api/v1/auth/dev-login")
        assert response.status_code == 404
        assert client.get("/api/v1/auth/me").json()["user"] is None
