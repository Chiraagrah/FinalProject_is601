# tests/e2e/test_api_power_modulus.py
"""E2E API: power and modulus calculations against the real server."""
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


def test_power_and_modulus(base_url, user):
    headers = _headers(base_url, user)
    p = requests.post(f"{base_url}/calculations", json={"type": "power", "inputs": [2, 8]}, headers=headers)
    m = requests.post(f"{base_url}/calculations", json={"type": "modulus", "inputs": [29, 6]}, headers=headers)
    assert p.status_code == 201 and p.json()["result"] == 256
    assert m.status_code == 201 and m.json()["result"] == 5

    bad = requests.post(f"{base_url}/calculations", json={"type": "modulus", "inputs": [3, 0]}, headers=headers)
    assert bad.status_code == 422

    upd = requests.put(f"{base_url}/calculations/{p.json()['id']}", json={"inputs": [3, 4]}, headers=headers)
    assert upd.status_code == 200 and upd.json()["result"] == 81
