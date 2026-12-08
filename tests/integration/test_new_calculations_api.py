# tests/integration/test_new_calculations_api.py
"""Integration tests for the power and modulus calculation types over HTTP (route + DB)."""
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
    data = {"first_name": "New", "last_name": "Calc", "email": f"newcalc_{suffix}@example.com",
            "username": f"newcalc_{suffix}", "password": PASSWORD, "confirm_password": PASSWORD}
    assert client.post("/auth/register", json=data).status_code == 201
    return auth_header(login_with_otp(client.post, data["username"], PASSWORD, data["email"]))


# ------------------------------------------------------------------------------
# Power & modulus through the API (route + DB)
# ------------------------------------------------------------------------------
@pytest.mark.parametrize("type_, inputs, expected", [
    ("power", [2, 10], 1024), ("power", [2, 3, 2], 64), ("modulus", [17, 5], 2), ("modulus", [100, 7, 3], 2),
])
def test_create_new_types(client, type_, inputs, expected):
    headers = _headers(client)
    resp = client.post("/calculations", json={"type": type_, "inputs": inputs}, headers=headers)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["type"] == type_ and body["result"] == pytest.approx(expected)
    # persisted with the right polymorphic type
    read = client.get(f"/calculations/{body['id']}", headers=headers).json()
    assert read["type"] == type_ and read["result"] == pytest.approx(expected)


@pytest.mark.parametrize("type_, inputs", [("modulus", [5, 0]), ("power", [0, -1])])
def test_create_new_types_schema_errors(client, type_, inputs):
    resp = client.post("/calculations", json={"type": type_, "inputs": inputs}, headers=_headers(client))
    assert resp.status_code == 422


@pytest.mark.parametrize("inputs", [[-8, 0.5], [10, 400]])
def test_create_power_model_errors_return_400(client, inputs):
    resp = client.post("/calculations", json={"type": "power", "inputs": inputs}, headers=_headers(client))
    assert resp.status_code == 400


def test_update_modulus_to_zero_divisor_returns_400(client):
    headers = _headers(client)
    calc = client.post("/calculations", json={"type": "modulus", "inputs": [10, 3]}, headers=headers).json()
    resp = client.put(f"/calculations/{calc['id']}", json={"inputs": [10, 0]}, headers=headers)
    assert resp.status_code == 400
    ok = client.put(f"/calculations/{calc['id']}", json={"inputs": [10, 4]}, headers=headers)
    assert ok.status_code == 200 and ok.json()["result"] == 2
