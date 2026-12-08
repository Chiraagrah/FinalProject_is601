# tests/e2e/conftest.py
"""Fixtures shared by the end-to-end tests (real uvicorn server)."""
from uuid import uuid4

import pytest
import requests

from tests.e2e.ui_helpers import PASSWORD


@pytest.fixture
def base_url(fastapi_server: str) -> str:
    """The test server URL without a trailing slash."""
    return fastapi_server.rstrip("/")


@pytest.fixture
def account(base_url) -> dict:
    """A freshly registered user (created through the API)."""
    suffix = uuid4().hex[:10]
    data = {"first_name": "Ui", "last_name": "Tester", "email": f"ui_{suffix}@example.com",
            "username": f"ui_{suffix}", "password": PASSWORD, "confirm_password": PASSWORD}
    assert requests.post(f"{base_url}/auth/register", json=data).status_code == 201
    return data
