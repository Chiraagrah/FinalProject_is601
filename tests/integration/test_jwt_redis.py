# tests/integration/test_jwt_redis.py
"""Tests for app/auth/jwt.py and app/auth/redis.py (Redis is faked)."""
import asyncio
import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.auth import jwt as auth_jwt
from app.auth import redis as auth_redis
from app.models.user import User
from app.schemas.token import TokenType


def run(coro):
    return asyncio.run(coro)


async def _not_blacklisted(jti):
    return False


async def _blacklisted(jti):
    return True


@pytest.fixture
def no_blacklist(monkeypatch):
    monkeypatch.setattr(auth_jwt, "is_blacklisted", _not_blacklisted)


# ------------------------------------------------------------------------------
# Redis helpers
# ------------------------------------------------------------------------------
class FakeRedis:
    def __init__(self):
        self.store = {}

    async def set(self, key, value, ex=None):
        self.store[key] = value

    async def exists(self, key):
        return 1 if key in self.store else 0


@pytest.fixture
def fake_redis(monkeypatch):
    fake = FakeRedis()
    if hasattr(auth_redis.get_redis, "redis"):
        del auth_redis.get_redis.redis
    with patch.object(auth_redis.aioredis, "from_url", return_value=fake) as from_url:
        yield fake, from_url
    if hasattr(auth_redis.get_redis, "redis"):
        del auth_redis.get_redis.redis


def test_get_redis_is_cached(fake_redis):
    fake, from_url = fake_redis
    assert run(auth_redis.get_redis()) is fake
    assert run(auth_redis.get_redis()) is fake
    from_url.assert_called_once()


def test_blacklist_roundtrip(fake_redis):
    assert run(auth_redis.is_blacklisted("abc")) is False
    run(auth_redis.add_to_blacklist("abc", 60))
    assert run(auth_redis.is_blacklisted("abc")) is True


# ------------------------------------------------------------------------------
# Token creation
# ------------------------------------------------------------------------------
def test_create_token_with_uuid_and_custom_expiry(no_blacklist):
    user_id = uuid.uuid4()
    token = auth_jwt.create_token(user_id, TokenType.ACCESS, expires_delta=timedelta(minutes=5))
    payload = run(auth_jwt.decode_token(token, TokenType.ACCESS))
    assert payload["sub"] == str(user_id)
    assert payload["type"] == TokenType.ACCESS.value


def test_create_refresh_token_default_expiry(no_blacklist):
    token = auth_jwt.create_token("user-1", TokenType.REFRESH)
    payload = run(auth_jwt.decode_token(token, TokenType.REFRESH))
    assert payload["type"] == TokenType.REFRESH.value


def test_create_token_encode_failure():
    with patch.object(auth_jwt.jwt, "encode", side_effect=Exception("boom")):
        with pytest.raises(HTTPException) as exc:
            auth_jwt.create_token("user-1", TokenType.ACCESS)
    assert exc.value.status_code == 500


# ------------------------------------------------------------------------------
# Token decoding
# ------------------------------------------------------------------------------
def test_decode_token_wrong_type(no_blacklist, monkeypatch):
    # Sign a refresh-type payload with the access secret to reach the type check
    monkeypatch.setattr(auth_jwt.settings, "JWT_REFRESH_SECRET_KEY", auth_jwt.settings.JWT_SECRET_KEY)
    token = auth_jwt.create_token("user-1", TokenType.REFRESH)
    with pytest.raises(HTTPException) as exc:
        run(auth_jwt.decode_token(token, TokenType.ACCESS))
    assert exc.value.detail == "Invalid token type"


def test_decode_token_blacklisted(monkeypatch):
    monkeypatch.setattr(auth_jwt, "is_blacklisted", _blacklisted)
    token = auth_jwt.create_token("user-1", TokenType.ACCESS)
    with pytest.raises(HTTPException) as exc:
        run(auth_jwt.decode_token(token, TokenType.ACCESS))
    assert exc.value.detail == "Token has been revoked"


def test_decode_token_expired(no_blacklist):
    token = auth_jwt.create_token("user-1", TokenType.ACCESS, expires_delta=timedelta(seconds=-10))
    with pytest.raises(HTTPException) as exc:
        run(auth_jwt.decode_token(token, TokenType.ACCESS))
    assert exc.value.detail == "Token has expired"


def test_decode_token_invalid(no_blacklist):
    with pytest.raises(HTTPException) as exc:
        run(auth_jwt.decode_token("not.a.token", TokenType.ACCESS))
    assert exc.value.detail == "Could not validate credentials"


# ------------------------------------------------------------------------------
# get_current_user (DB-backed dependency in jwt.py)
# ------------------------------------------------------------------------------
def test_get_current_user_success(no_blacklist, test_user, db_session):
    token = auth_jwt.create_token(test_user.id, TokenType.ACCESS)
    user = run(auth_jwt.get_current_user(token=token, db=db_session))
    assert user.id == test_user.id


def test_get_current_user_not_found(no_blacklist, db_session):
    token = auth_jwt.create_token(uuid.uuid4(), TokenType.ACCESS)
    with pytest.raises(HTTPException) as exc:
        run(auth_jwt.get_current_user(token=token, db=db_session))
    assert exc.value.status_code == 401
    assert "User not found" in exc.value.detail


def test_get_current_user_inactive(no_blacklist, test_user, db_session):
    test_user.is_active = False
    db_session.commit()
    token = auth_jwt.create_token(test_user.id, TokenType.ACCESS)
    with pytest.raises(HTTPException) as exc:
        run(auth_jwt.get_current_user(token=token, db=db_session))
    assert exc.value.status_code == 401
    assert "Inactive user" in exc.value.detail


def test_password_hash_helpers():
    hashed = auth_jwt.get_password_hash("SecurePass123!")
    assert auth_jwt.verify_password("SecurePass123!", hashed)
    assert not auth_jwt.verify_password("wrong", hashed)
    assert User.hash_password("x" * 8) != "x" * 8
