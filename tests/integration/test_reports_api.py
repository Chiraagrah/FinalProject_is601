# tests/integration/test_reports_api.py
"""Integration tests for GET /reports/summary."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import auth_header, login_with_otp

PASSWORD = "SecurePass123!"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _headers(client) -> dict:
    suffix = uuid.uuid4().hex[:10]
    data = {"first_name": "Rep", "last_name": "Ort", "email": f"rep_{suffix}@example.com",
            "username": f"rep_{suffix}", "password": PASSWORD, "confirm_password": PASSWORD}
    assert client.post("/auth/register", json=data).status_code == 201
    return auth_header(login_with_otp(client.post, data["username"], PASSWORD, data["email"]))


def test_summary_requires_auth(client):
    assert client.get("/reports/summary").status_code == 401


def test_summary_for_new_user_is_empty(client):
    body = client.get("/reports/summary", headers=_headers(client)).json()
    assert body["total_calculations"] == 0
    assert body["most_used_type"] is None
    assert body["recent"] == []


def test_summary_reflects_calculations(client):
    headers = _headers(client)
    for type_, inputs in [("power", [2, 3]), ("power", [3, 2]), ("modulus", [10, 4]), ("addition", [1, 2, 3])]:
        assert client.post("/calculations", json={"type": type_, "inputs": inputs}, headers=headers).status_code == 201

    body = client.get("/reports/summary", headers=headers).json()
    assert body["total_calculations"] == 4
    assert body["counts_by_type"]["power"] == 2
    assert body["counts_by_type"]["modulus"] == 1
    assert body["most_used_type"] == "power"
    assert body["average_operands"] == pytest.approx(2.25)
    assert body["average_result"] == pytest.approx((8 + 9 + 2 + 6) / 4)
    assert body["min_result"] == 2 and body["max_result"] == 9
    assert len(body["recent"]) == 4 and body["recent"][0]["type"] == "addition"


def test_summary_only_counts_own_calculations(client):
    a, b = _headers(client), _headers(client)
    client.post("/calculations", json={"type": "addition", "inputs": [1, 1]}, headers=a)
    assert client.get("/reports/summary", headers=b).json()["total_calculations"] == 0


def test_summary_updates_after_delete(client):
    headers = _headers(client)
    calc = client.post("/calculations", json={"type": "modulus", "inputs": [9, 4]}, headers=headers).json()
    assert client.get("/reports/summary", headers=headers).json()["total_calculations"] == 1
    client.delete(f"/calculations/{calc['id']}", headers=headers)
    assert client.get("/reports/summary", headers=headers).json()["total_calculations"] == 0
