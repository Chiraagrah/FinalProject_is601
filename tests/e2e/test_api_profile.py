# tests/e2e/test_api_profile.py
"""E2E API: profile update, password change, revoked session and re-login."""
from uuid import uuid4

import pytest
import requests

from tests.helpers import auth_header, login_with_otp

PASSWORD = "SecurePass123!"


@pytest.fixture
def user(base_url) -> dict:
    suffix = uuid4().hex[:10]
    data = {"first_name": "E2E", "last_name": "User", "email": f"e2e_{suffix}@example.com",
            "username": f"e2e_{suffix}", "password": PASSWORD, "confirm_password": PASSWORD}
    assert requests.post(f"{base_url}/auth/register", json=data).status_code == 201
    return data


def _headers(base_url, user) -> dict:
    return auth_header(login_with_otp(requests.post, user["username"], PASSWORD, user["email"],
                                      base_url=base_url))


def test_profile_password_change_and_relogin(base_url, user):
    tokens = login_with_otp(requests.post, user["username"], PASSWORD, user["email"], base_url=base_url)
    headers = auth_header(tokens)

    upd = requests.put(f"{base_url}/users/me", json={"first_name": "Updated"}, headers=headers)
    assert upd.status_code == 200 and upd.json()["first_name"] == "Updated"

    new_pw = "Another789!"
    chg = requests.post(f"{base_url}/users/me/change-password", headers=headers, json={
        "current_password": PASSWORD, "new_password": new_pw, "confirm_new_password": new_pw})
    assert chg.status_code == 200

    assert requests.get(f"{base_url}/users/me", headers=headers).status_code == 401
    assert requests.post(f"{base_url}/auth/login",
                         json={"username": user["username"], "password": PASSWORD}).status_code == 401
    relog = login_with_otp(requests.post, user["username"], new_pw, user["email"], base_url=base_url)
    me = requests.get(f"{base_url}/users/me", headers=auth_header(relog)).json()
    assert me["first_name"] == "Updated"
