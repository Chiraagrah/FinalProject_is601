# tests/e2e/test_api_two_factor.py
"""E2E API: two-step login against the real server."""
from uuid import uuid4

import pytest
import requests

from tests.helpers import auth_header, count_emails_to, latest_otp_for, login_with_otp, wrong_code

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


def test_wrong_otp_then_right_otp(base_url, user):
    before = count_emails_to(user["email"])
    challenge = requests.post(f"{base_url}/auth/login",
                              json={"username": user["username"], "password": PASSWORD}).json()
    code = latest_otp_for(user["email"], after_count=before)

    bad = requests.post(f"{base_url}/auth/verify-otp",
                        json={"challenge_id": challenge["challenge_id"], "otp": wrong_code(code)})
    assert bad.status_code == 401

    good = requests.post(f"{base_url}/auth/verify-otp",
                         json={"challenge_id": challenge["challenge_id"], "otp": code})
    assert good.status_code == 200
    assert good.json()["username"] == user["username"]


def test_protected_routes_need_verified_token(base_url, user):
    assert requests.get(f"{base_url}/calculations").status_code == 401
    tokens = login_with_otp(requests.post, user["username"], PASSWORD, user["email"], base_url=base_url)
    assert requests.get(f"{base_url}/calculations", headers=auth_header(tokens)).status_code == 200


def test_swagger_password_form_is_disabled(base_url, user):
    resp = requests.post(f"{base_url}/auth/token", data={"username": user["username"], "password": PASSWORD})
    assert resp.status_code == 403
