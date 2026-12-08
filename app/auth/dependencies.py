# app/auth/dependencies.py
"""
Authentication dependencies for protected routes.

``get_current_user`` validates the bearer token *and* loads the user from
the database, so that:
    * deleted users' tokens stop working,
    * refresh tokens cannot be used as access tokens,
    * tokens issued before the last password change are rejected (their
      ``pwv`` claim no longer matches ``User.password_version``).
"""
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.models.user import User

# Swagger's "Authorize" dialog posts to /auth/token. That endpoint cannot do
# two-step verification, so it explains how to get a token instead; paste the
# access_token from /auth/verify-otp into the dialog's bearer field.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token")


def _credentials_exception(detail: str = "Could not validate credentials") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def decode_access_token(token: str) -> dict:
    """Decode an access token and return its payload, or raise 401."""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise _credentials_exception()
    if payload.get("type") != "access":
        raise _credentials_exception()
    return payload


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Return the User that owns a valid access token, or raise 401."""
    payload = decode_access_token(token)

    try:
        user_id = UUID(str(payload.get("sub")))
    except (ValueError, TypeError):
        raise _credentials_exception()

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise _credentials_exception()

    if payload.get("pwv", 0) != user.password_version:
        raise _credentials_exception("Session expired after password change. Please sign in again.")

    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """
    Dependency to ensure that the current user is active.
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Inactive user"
        )
    return current_user
