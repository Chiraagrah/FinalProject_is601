# app/auth/otp.py
"""
Two-step verification (email OTP) logic.

Flow:
    1. ``POST /auth/login`` verifies the password, then calls
       :func:`create_login_challenge` and :func:`send_login_otp_email`.
       The client receives a ``challenge_id`` (no tokens yet).
    2. ``POST /auth/verify-otp`` calls :func:`verify_login_challenge`; on success
       the route issues the JWT access/refresh tokens.
    3. ``POST /auth/resend-otp`` calls :func:`resend_login_challenge`.

Security properties:
    * Codes come from :mod:`secrets` and only an HMAC-SHA256 of
      ``challenge_id:code`` (keyed with the JWT secret) is stored.
    * Codes expire after ``OTP_EXPIRE_MINUTES``.
    * A challenge is locked after ``OTP_MAX_ATTEMPTS`` wrong guesses.
    * A challenge can be used once; starting a new login invalidates older ones.
    * Resends are rate limited (cooldown) and capped (``MAX_RESENDS``).
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Tuple
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.otp import LoginOTP
from app.models.user import User
from app.services.email import send_email

MAX_RESENDS = 3


class OTPError(Exception):
    """A two-step verification failure that maps onto an HTTP error."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------------------
# Pure helpers
# ------------------------------------------------------------------------------
def generate_otp_code(length: int | None = None) -> str:
    """Return a cryptographically random numeric code, zero-padded to ``length``."""
    length = length or settings.OTP_LENGTH
    if length < 4:
        raise ValueError("OTP length must be at least 4 digits")
    return str(secrets.randbelow(10 ** length)).zfill(length)


def hash_otp(challenge_id: UUID | str, code: str) -> str:
    """HMAC the code, bound to its challenge so hashes can't be reused across rows."""
    message = f"{challenge_id}:{code}".encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def otp_matches(challenge_id: UUID | str, code: str, code_hash: str) -> bool:
    """Constant-time comparison of a submitted code against the stored hash."""
    return hmac.compare_digest(hash_otp(challenge_id, code), code_hash)


def mask_email(email: str) -> str:
    """Hide most of the local part: ``chirag@njit.edu`` -> ``c****g@njit.edu``."""
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    if len(local) <= 2:
        masked = local[0] + "*" * (len(local) - 1)
    else:
        masked = local[0] + "*" * (len(local) - 2) + local[-1]
    return f"{masked}@{domain}"


def build_otp_email(user: User, code: str) -> Tuple[str, str, str]:
    """Return (subject, text, html) for the login code email."""
    minutes = settings.OTP_EXPIRE_MINUTES
    subject = f"Your Calculations App login code: {code}"
    text = (
        f"Hi {user.first_name},\n\n"
        f"Your verification code is: {code}\n\n"
        f"It expires in {minutes} minutes. If you did not try to sign in, "
        f"change your password immediately.\n\n"
        f"- Calculations App"
    )
    html = (
        f"<p>Hi {user.first_name},</p>"
        f"<p>Your verification code is:</p>"
        f"<p style=\"font-size:28px;font-weight:bold;letter-spacing:6px\">{code}</p>"
        f"<p>It expires in {minutes} minutes. If you did not try to sign in, "
        f"change your password immediately.</p>"
    )
    return subject, text, html


# ------------------------------------------------------------------------------
# Database operations
# ------------------------------------------------------------------------------
def _new_code_for(otp: LoginOTP, now: datetime) -> str:
    code = generate_otp_code()
    otp.code_hash = hash_otp(otp.id, code)
    otp.attempts = 0
    otp.expires_at = now + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)
    otp.last_sent_at = now
    return code


def create_login_challenge(db: Session, user: User) -> Tuple[LoginOTP, str]:
    """
    Invalidate the user's pending challenges and create a fresh one.

    Returns:
        (LoginOTP, code) - the plain code must only be emailed, never returned to the client.
    """
    now = utcnow()
    db.query(LoginOTP).filter(
        LoginOTP.user_id == user.id, LoginOTP.consumed_at.is_(None)
    ).update({LoginOTP.consumed_at: now}, synchronize_session=False)

    otp = LoginOTP(id=uuid4(), user_id=user.id, created_at=now)
    code = _new_code_for(otp, now)
    db.add(otp)
    db.flush()
    return otp, code


def send_login_otp_email(user: User, code: str) -> str:
    subject, text, html = build_otp_email(user, code)
    return send_email(user.email, subject, text, html)


def _get_active_challenge(db: Session, challenge_id: UUID | str) -> LoginOTP:
    try:
        challenge_uuid = challenge_id if isinstance(challenge_id, UUID) else UUID(str(challenge_id))
    except ValueError:
        raise OTPError(400, "Invalid verification session.")

    otp = db.query(LoginOTP).filter(LoginOTP.id == challenge_uuid).first()
    if otp is None or otp.is_consumed:
        raise OTPError(401, "Verification session is no longer valid. Please sign in again.")
    return otp


def verify_login_challenge(db: Session, challenge_id: UUID | str, code: str) -> User:
    """
    Check a submitted code. Commits attempt counters so they survive failures.

    Returns:
        User: the user whose login is now fully verified.

    Raises:
        OTPError: invalid/expired/locked challenge or wrong code.
    """
    otp = _get_active_challenge(db, challenge_id)
    now = utcnow()

    if otp.is_expired(now):
        otp.consumed_at = now
        db.commit()
        raise OTPError(401, "Verification code has expired. Please request a new code.")

    if otp.attempts >= settings.OTP_MAX_ATTEMPTS:
        otp.consumed_at = now
        db.commit()
        raise OTPError(429, "Too many incorrect attempts. Please sign in again.")

    if not otp_matches(otp.id, code, otp.code_hash):
        otp.attempts += 1
        remaining = settings.OTP_MAX_ATTEMPTS - otp.attempts
        if remaining <= 0:
            otp.consumed_at = now
            db.commit()
            raise OTPError(429, "Too many incorrect attempts. Please sign in again.")
        db.commit()
        plural = "s" if remaining != 1 else ""
        raise OTPError(401, f"Invalid verification code. {remaining} attempt{plural} remaining.")

    otp.consumed_at = now
    user = otp.user
    if user is None or not user.is_active:
        db.commit()
        raise OTPError(401, "Account is not available.")
    return user


def resend_login_challenge(db: Session, challenge_id: UUID | str) -> Tuple[LoginOTP, str]:
    """
    Issue a new code for an existing, still-valid challenge.

    Raises:
        OTPError: cooldown not elapsed (429), resend limit reached (429) or invalid challenge.
    """
    otp = _get_active_challenge(db, challenge_id)
    now = utcnow()

    elapsed = (now - _aware(otp.last_sent_at)).total_seconds()
    wait = settings.OTP_RESEND_COOLDOWN_SECONDS - int(elapsed)
    if wait > 0:
        raise OTPError(429, f"Please wait {wait} seconds before requesting a new code.")

    if otp.resend_count >= MAX_RESENDS:
        otp.consumed_at = now
        db.commit()
        raise OTPError(429, "Resend limit reached. Please sign in again.")

    otp.resend_count += 1
    code = _new_code_for(otp, now)
    db.flush()
    return otp, code
