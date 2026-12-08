# tests/integration/test_main_api.py
"""
In-process API tests for app/main.py using FastAPI's TestClient.

The e2e tests exercise the same endpoints against a uvicorn subprocess, which
coverage cannot measure; these tests run the app in-process so every route
and error branch is covered.
"""
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.calculation import Calculation
from app.models.user import User
from tests.helpers import auth_header, login_with_otp

PASSWORD = "SecurePass123!"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # context manager runs the lifespan handler
        yield c


def _register(client) -> dict:
    suffix = uuid.uuid4().hex[:10]
    payload = {
        "first_name": "Api",
        "last_name": "Tester",
        "email": f"api_{suffix}@example.com",
        "username": f"api_{suffix}",
        "password": PASSWORD,
        "confirm_password": PASSWORD,
    }
    resp = client.post("/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return payload


@pytest.fixture
def auth_headers(client) -> dict:
    user = _register(client)
    tokens = login_with_otp(client.post, user["username"], PASSWORD, user["email"])
    return auth_header(tokens)


# ------------------------------------------------------------------------------
# Web pages & health
# ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "path",
    ["/", "/login", "/register", "/dashboard", "/dashboard/view/abc", "/dashboard/edit/abc", "/profile"],
)
def test_web_pages_render(client, path):
    resp = client.get(path)
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


# ------------------------------------------------------------------------------
# Auth
# ------------------------------------------------------------------------------
def test_register_duplicate_returns_400(client):
    user = _register(client)
    resp = client.post("/auth/register", json=user)
    assert resp.status_code == 400
    assert "already exists" in resp.json()["detail"]


def test_login_json_returns_otp_challenge_not_tokens(client):
    user = _register(client)
    resp = client.post("/auth/login", json={"username": user["email"], "password": PASSWORD})
    assert resp.status_code == 200
    body = resp.json()
    assert body["otp_required"] is True
    assert body["challenge_id"]
    assert body["email_hint"].endswith("@example.com") and "*" in body["email_hint"]
    assert "access_token" not in body


def test_full_two_step_login_returns_tokens(client):
    user = _register(client)
    body = login_with_otp(client.post, user["username"], PASSWORD, user["email"])
    assert body["token_type"] == "bearer"
    assert body["username"] == user["username"]
    assert body["access_token"] and body["refresh_token"]


def test_verify_otp_naive_expiry_is_made_aware(client, monkeypatch):
    user = _register(client)
    original = User.issue_tokens.__func__

    def fake_issue_tokens(cls, db, u):
        result = original(cls, db, u)
        result["expires_at"] = datetime.utcnow() + timedelta(minutes=30)  # naive
        return result

    monkeypatch.setattr(User, "issue_tokens", classmethod(fake_issue_tokens))
    body = login_with_otp(client.post, user["username"], PASSWORD, user["email"])
    assert body["expires_at"].endswith("Z") or "+00:00" in body["expires_at"]


def test_login_json_invalid_credentials(client):
    resp = client.post("/auth/login", json={"username": "nobody_here", "password": "WrongPass123!"})
    assert resp.status_code == 401


def test_login_form_requires_two_step(client):
    user = _register(client)
    resp = client.post("/auth/token", data={"username": user["username"], "password": PASSWORD})
    assert resp.status_code == 403
    assert "/auth/verify-otp" in resp.json()["detail"]


# ------------------------------------------------------------------------------
# Calculations (BREAD)
# ------------------------------------------------------------------------------
def test_calculations_require_auth(client):
    assert client.get("/calculations").status_code == 401


def test_calculation_bread_flow(client, auth_headers):
    created = client.post(
        "/calculations", json={"type": "multiplication", "inputs": [2, 3, 4]}, headers=auth_headers
    )
    assert created.status_code == 201, created.text
    calc = created.json()
    assert calc["result"] == 24
    calc_id = calc["id"]

    listed = client.get("/calculations", headers=auth_headers)
    assert listed.status_code == 200
    assert any(c["id"] == calc_id for c in listed.json())

    read = client.get(f"/calculations/{calc_id}", headers=auth_headers)
    assert read.status_code == 200
    assert read.json()["inputs"] == [2, 3, 4]

    updated = client.put(f"/calculations/{calc_id}", json={"inputs": [5, 5]}, headers=auth_headers)
    assert updated.status_code == 200
    assert updated.json()["result"] == 25

    # Update without inputs leaves the result untouched
    unchanged = client.put(f"/calculations/{calc_id}", json={}, headers=auth_headers)
    assert unchanged.status_code == 200
    assert unchanged.json()["result"] == 25

    deleted = client.delete(f"/calculations/{calc_id}", headers=auth_headers)
    assert deleted.status_code == 204
    assert client.get(f"/calculations/{calc_id}", headers=auth_headers).status_code == 404


def test_create_calculation_value_error_returns_400(client, auth_headers, monkeypatch):
    def boom(**kwargs):
        raise ValueError("bad calculation")

    monkeypatch.setattr(Calculation, "create", staticmethod(boom))
    resp = client.post("/calculations", json={"type": "addition", "inputs": [1, 2]}, headers=auth_headers)
    assert resp.status_code == 400
    assert resp.json()["detail"] == "bad calculation"


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_calculation_invalid_id_returns_400(client, auth_headers, method):
    kwargs = {"headers": auth_headers}
    if method == "put":
        kwargs["json"] = {"inputs": [1, 2]}
    resp = getattr(client, method)("/calculations/not-a-uuid", **kwargs)
    assert resp.status_code == 400


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_calculation_missing_returns_404(client, auth_headers, method):
    kwargs = {"headers": auth_headers}
    if method == "put":
        kwargs["json"] = {"inputs": [1, 2]}
    resp = getattr(client, method)(f"/calculations/{uuid.uuid4()}", **kwargs)
    assert resp.status_code == 404


def test_update_with_zero_divisor_returns_400(client, auth_headers):
    created = client.post("/calculations", json={"type": "division", "inputs": [10, 2]}, headers=auth_headers)
    calc_id = created.json()["id"]
    resp = client.put(f"/calculations/{calc_id}", json={"inputs": [10, 0]}, headers=auth_headers)
    assert resp.status_code == 400
    assert "divide by zero" in resp.json()["detail"]
    # the stored calculation is unchanged
    assert client.get(f"/calculations/{calc_id}", headers=auth_headers).json()["result"] == 5


def test_list_is_newest_first(client, auth_headers):
    first = client.post("/calculations", json={"type": "addition", "inputs": [1, 1]}, headers=auth_headers).json()
    second = client.post("/calculations", json={"type": "addition", "inputs": [2, 2]}, headers=auth_headers).json()
    ids = [c["id"] for c in client.get("/calculations", headers=auth_headers).json()]
    assert ids.index(second["id"]) < ids.index(first["id"])
