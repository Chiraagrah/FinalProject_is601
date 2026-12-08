# tests/integration/test_profile_api.py
"""Integration tests for the profile and password-change routes."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.user import User
from tests.helpers import auth_header, login_with_otp

PASSWORD = "SecurePass123!"
NEW_PASSWORD = "BrandNew456!"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _register(client) -> dict:
    suffix = uuid.uuid4().hex[:10]
    data = {"first_name": "Pro", "last_name": "File", "email": f"pro_{suffix}@example.com",
            "username": f"pro_{suffix}", "password": PASSWORD, "confirm_password": PASSWORD}
    assert client.post("/auth/register", json=data).status_code == 201
    return data


@pytest.fixture
def account(client):
    data = _register(client)
    tokens = login_with_otp(client.post, data["username"], PASSWORD, data["email"])
    return data, auth_header(tokens)


def test_profile_requires_auth(client):
    assert client.get("/users/me").status_code == 401
    assert client.put("/users/me", json={"first_name": "X"}).status_code == 401
    assert client.post("/users/me/change-password", json={}).status_code == 401


def test_read_profile(client, account):
    data, headers = account
    body = client.get("/users/me", headers=headers).json()
    assert body["username"] == data["username"]
    assert body["email"] == data["email"]
    assert "password" not in body


def test_update_names_and_username(client, db_session, account):
    data, headers = account
    new_username = f"renamed_{uuid.uuid4().hex[:8]}"
    resp = client.put("/users/me", json={"first_name": "Grace", "last_name": "Hopper",
                                         "username": new_username}, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["first_name"], body["last_name"], body["username"]) == ("Grace", "Hopper", new_username)
    stored = db_session.query(User).filter(User.username == new_username).one()
    assert stored.first_name == "Grace"


def test_empty_update_is_a_no_op(client, account):
    data, headers = account
    resp = client.put("/users/me", json={}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["username"] == data["username"]


def test_duplicate_username_conflict(client, account):
    other = _register(client)
    _, headers = account
    resp = client.put("/users/me", json={"username": other["username"]}, headers=headers)
    assert resp.status_code == 409
    assert "already exists" in resp.json()["detail"]


def test_duplicate_email_conflict(client, account):
    other = _register(client)
    _, headers = account
    resp = client.put("/users/me", json={"email": other["email"], "current_password": PASSWORD},
                      headers=headers)
    assert resp.status_code == 409


def test_email_change_requires_current_password(client, account):
    _, headers = account
    resp = client.put("/users/me", json={"email": f"new_{uuid.uuid4().hex[:6]}@example.com"}, headers=headers)
    assert resp.status_code == 400
    assert "Current password is required" in resp.json()["detail"]


def test_email_change_rejects_wrong_password(client, account):
    _, headers = account
    resp = client.put("/users/me", json={"email": f"new_{uuid.uuid4().hex[:6]}@example.com",
                                         "current_password": "WrongPass123!"}, headers=headers)
    assert resp.status_code == 400
    assert "incorrect" in resp.json()["detail"]


def test_email_change_then_otp_goes_to_new_address(client, account):
    data, headers = account
    new_email = f"moved_{uuid.uuid4().hex[:6]}@example.com"
    resp = client.put("/users/me", json={"email": new_email, "current_password": PASSWORD}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["email"] == new_email
    tokens = login_with_otp(client.post, data["username"], PASSWORD, new_email)
    assert tokens["email"] == new_email


def test_same_email_needs_no_password(client, account):
    data, headers = account
    resp = client.put("/users/me", json={"email": data["email"]}, headers=headers)
    assert resp.status_code == 200


def test_invalid_profile_fields_rejected(client, account):
    _, headers = account
    assert client.put("/users/me", json={"username": "ab"}, headers=headers).status_code == 422
    assert client.put("/users/me", json={"email": "bad"}, headers=headers).status_code == 422


def test_change_password_full_flow(client, account, db_session):
    data, headers = account
    resp = client.post("/users/me/change-password", json={
        "current_password": PASSWORD, "new_password": NEW_PASSWORD, "confirm_new_password": NEW_PASSWORD,
    }, headers=headers)
    assert resp.status_code == 200
    assert "sign in again" in resp.json()["message"]

    # stored as a new bcrypt hash, never plaintext
    user = db_session.query(User).filter(User.username == data["username"]).one()
    assert user.password != NEW_PASSWORD and user.password.startswith("$2")
    assert user.verify_password(NEW_PASSWORD) and not user.verify_password(PASSWORD)
    assert user.password_changed_at is not None

    # old session is revoked
    assert client.get("/users/me", headers=headers).status_code == 401
    # old password no longer works, new one does (with OTP)
    assert client.post("/auth/login", json={"username": data["username"], "password": PASSWORD}).status_code == 401
    tokens = login_with_otp(client.post, data["username"], NEW_PASSWORD, data["email"])
    assert client.get("/users/me", headers=auth_header(tokens)).status_code == 200


def test_change_password_wrong_current(client, account):
    _, headers = account
    resp = client.post("/users/me/change-password", json={
        "current_password": "WrongPass123!", "new_password": NEW_PASSWORD, "confirm_new_password": NEW_PASSWORD,
    }, headers=headers)
    assert resp.status_code == 400
    assert resp.json()["detail"] == "Current password is incorrect"


@pytest.mark.parametrize("new, confirm", [
    ("weakpass", "weakpass"),            # fails strength rules
    (NEW_PASSWORD, "Mismatch999!"),      # confirmation mismatch
    (PASSWORD, PASSWORD),                # same as current
])
def test_change_password_validation(client, account, new, confirm):
    _, headers = account
    resp = client.post("/users/me/change-password", json={
        "current_password": PASSWORD, "new_password": new, "confirm_new_password": confirm,
    }, headers=headers)
    assert resp.status_code == 422


def test_model_change_password_rejects_reusing_current(db_session):
    suffix = uuid.uuid4().hex[:8]
    user = User(first_name="A", last_name="B", email=f"m_{suffix}@example.com", username=f"m_{suffix}",
                password=User.hash_password(PASSWORD))
    # PasswordUpdate blocks identical strings; the model also guards it directly
    with pytest.raises(ValueError, match="different"):
        user.change_password(PASSWORD, PASSWORD)
    with pytest.raises(ValueError, match="incorrect"):
        user.change_password("nope", NEW_PASSWORD)


def test_password_version_handles_naive_datetime():
    from datetime import datetime
    user = User(first_name="A", last_name="B", email="v@example.com", username="vv", password="x")
    assert user.password_version == 0
    user.password_changed_at = datetime(2026, 1, 1)
    assert user.password_version > 0
