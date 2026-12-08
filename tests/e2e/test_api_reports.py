# tests/e2e/test_api_reports.py
"""E2E API: GET /reports/summary against the real server."""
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


def test_summary(base_url, user):
    headers = _headers(base_url, user)
    assert requests.get(f"{base_url}/reports/summary").status_code == 401
    assert requests.get(f"{base_url}/reports/summary", headers=headers).json()["total_calculations"] == 0

    requests.post(f"{base_url}/calculations", json={"type": "power", "inputs": [2, 8]}, headers=headers)
    requests.post(f"{base_url}/calculations", json={"type": "modulus", "inputs": [29, 6]}, headers=headers)

    summary = requests.get(f"{base_url}/reports/summary", headers=headers).json()
    assert summary["total_calculations"] == 2
    assert summary["counts_by_type"]["power"] == 1 and summary["counts_by_type"]["modulus"] == 1
    assert summary["max_result"] == 256 and summary["min_result"] == 5
    assert summary["average_operands"] == 2
