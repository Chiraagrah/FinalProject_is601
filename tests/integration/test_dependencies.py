# tests/integration/test_dependencies.py
"""Tests for the DB-backed authentication dependencies in app/auth/dependencies.py."""
import uuid

import pytest
from fastapi import HTTPException, status
from jose import jwt

from app.auth.dependencies import decode_access_token, get_current_active_user, get_current_user
from app.core.config import settings
from app.models.user import User


def _make_user(db_session, **overrides) -> User:
    suffix = uuid.uuid4().hex[:8]
    user = User(
        first_name="Dep", last_name="Tester", email=f"dep_{suffix}@example.com",
        username=f"dep_{suffix}", password=User.hash_password("SecurePass123!"),
        **overrides,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _access_token_for(db_session, user) -> str:
    return User.issue_tokens(db_session, user)["access_token"]


def test_valid_token_returns_db_user(db_session):
    user = _make_user(db_session)
    token = _access_token_for(db_session, user)
    current = get_current_user(token=token, db=db_session)
    assert current.id == user.id
    assert current.username == user.username


def test_garbage_token_is_rejected(db_session):
    with pytest.raises(HTTPException) as exc:
        get_current_user(token="not-a-jwt", db=db_session)
    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
    assert exc.value.detail == "Could not validate credentials"


def test_refresh_token_cannot_be_used_as_access_token(db_session):
    user = _make_user(db_session)
    refresh = User.issue_tokens(db_session, user)["refresh_token"]
    with pytest.raises(HTTPException) as exc:
        get_current_user(token=refresh, db=db_session)
    assert exc.value.status_code == 401


def test_token_with_wrong_type_claim_is_rejected():
    token = jwt.encode({"sub": str(uuid.uuid4()), "type": "refresh"},
                       settings.JWT_SECRET_KEY, algorithm=settings.ALGORITHM)
    with pytest.raises(HTTPException):
        decode_access_token(token)


@pytest.mark.parametrize("sub", [None, "not-a-uuid"])
def test_token_with_bad_subject_is_rejected(db_session, sub):
    payload = {"type": "access"}
    if sub is not None:
        payload["sub"] = sub
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.ALGORITHM)
    with pytest.raises(HTTPException) as exc:
        get_current_user(token=token, db=db_session)
    assert exc.value.status_code == 401


def test_token_for_deleted_user_is_rejected(db_session):
    user = _make_user(db_session)
    token = _access_token_for(db_session, user)
    db_session.delete(user)
    db_session.commit()
    with pytest.raises(HTTPException) as exc:
        get_current_user(token=token, db=db_session)
    assert exc.value.status_code == 401


def test_token_issued_before_password_change_is_rejected(db_session):
    user = _make_user(db_session)
    old_token = _access_token_for(db_session, user)
    user.change_password("SecurePass123!", "BrandNew456!")
    db_session.commit()

    with pytest.raises(HTTPException) as exc:
        get_current_user(token=old_token, db=db_session)
    assert "password change" in exc.value.detail

    new_token = _access_token_for(db_session, user)
    assert get_current_user(token=new_token, db=db_session).id == user.id


def test_active_user_passes(db_session):
    user = _make_user(db_session)
    assert get_current_active_user(current_user=user) is user


def test_inactive_user_is_rejected(db_session):
    user = _make_user(db_session, is_active=False)
    with pytest.raises(HTTPException) as exc:
        get_current_active_user(current_user=user)
    assert exc.value.status_code == status.HTTP_400_BAD_REQUEST
    assert exc.value.detail == "Inactive user"
