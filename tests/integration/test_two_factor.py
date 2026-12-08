# tests/integration/test_two_factor.py
"""
Integration tests for two-step login: OTP challenges in the database and the
/auth/login, /auth/verify-otp and /auth/resend-otp routes.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth import otp as otp_module
from app.auth.otp import (
    MAX_RESENDS,
    OTPError,
    create_login_challenge,
    hash_otp,
    resend_login_challenge,
    verify_login_challenge,
)
from app.core.config import settings
from app.main import app
from app.models.otp import LoginOTP
from app.models.user import User
from app.services.email import EmailDeliveryError
from tests.helpers import count_emails_to, latest_otp_for, wrong_code

PASSWORD = "SecurePass123!"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def user(db_session) -> User:
    suffix = uuid.uuid4().hex[:8]
    u = User(first_name="Otp", last_name="Tester", email=f"otp_{suffix}@example.com",
             username=f"otp_{suffix}", password=User.hash_password(PASSWORD))
    db_session.add(u)
    db_session.commit()
    db_session.refresh(u)
    return u


def _start_login(client, user):
    before = count_emails_to(user.email)
    resp = client.post("/auth/login", json={"username": user.username, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return resp.json(), latest_otp_for(user.email, after_count=before)


# ------------------------------------------------------------------------------
# Challenge lifecycle (database layer)
# ------------------------------------------------------------------------------
def test_challenge_stores_only_a_hash(db_session, user):
    otp, code = create_login_challenge(db_session, user)
    db_session.commit()
    assert otp.code_hash == hash_otp(otp.id, code)
    assert code not in otp.code_hash
    assert otp.attempts == 0 and otp.consumed_at is None
    assert not otp.is_expired()
    assert "LoginOTP" in repr(otp)


def test_verify_success_consumes_challenge(db_session, user):
    otp, code = create_login_challenge(db_session, user)
    db_session.commit()
    assert verify_login_challenge(db_session, otp.id, code).id == user.id
    db_session.commit()
    with pytest.raises(OTPError) as exc:  # single use
        verify_login_challenge(db_session, otp.id, code)
    assert exc.value.status_code == 401


def test_new_login_invalidates_previous_challenge(db_session, user):
    first, first_code = create_login_challenge(db_session, user)
    db_session.commit()
    second, second_code = create_login_challenge(db_session, user)
    db_session.commit()
    with pytest.raises(OTPError):
        verify_login_challenge(db_session, first.id, first_code)
    assert verify_login_challenge(db_session, second.id, second_code).id == user.id


def test_expired_code_is_rejected(db_session, user):
    otp, code = create_login_challenge(db_session, user)
    otp.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    with pytest.raises(OTPError, match="expired") as exc:
        verify_login_challenge(db_session, otp.id, code)
    assert exc.value.status_code == 401
    db_session.refresh(otp)
    assert otp.consumed_at is not None


def test_is_expired_handles_naive_datetimes():
    otp = LoginOTP(expires_at=datetime.utcnow() - timedelta(minutes=1))
    assert otp.is_expired()


def test_wrong_code_counts_attempts_then_locks(db_session, user, monkeypatch):
    monkeypatch.setattr(settings, "OTP_MAX_ATTEMPTS", 3)
    otp, code = create_login_challenge(db_session, user)
    db_session.commit()
    bad = wrong_code(code)

    with pytest.raises(OTPError, match="2 attempts remaining"):
        verify_login_challenge(db_session, otp.id, bad)
    with pytest.raises(OTPError, match="1 attempt remaining"):
        verify_login_challenge(db_session, otp.id, bad)
    with pytest.raises(OTPError) as exc:
        verify_login_challenge(db_session, otp.id, bad)
    assert exc.value.status_code == 429
    # even the right code no longer works
    with pytest.raises(OTPError):
        verify_login_challenge(db_session, otp.id, code)


def test_attempt_limit_reached_before_check(db_session, user, monkeypatch):
    otp, code = create_login_challenge(db_session, user)
    otp.attempts = settings.OTP_MAX_ATTEMPTS
    db_session.commit()
    with pytest.raises(OTPError) as exc:
        verify_login_challenge(db_session, otp.id, code)
    assert exc.value.status_code == 429


@pytest.mark.parametrize("challenge_id, status", [("not-a-uuid", 400), (uuid.uuid4(), 401)])
def test_unknown_challenge(db_session, challenge_id, status):
    with pytest.raises(OTPError) as exc:
        verify_login_challenge(db_session, challenge_id, "123456")
    assert exc.value.status_code == status


def test_inactive_user_cannot_finish_login(db_session, user):
    otp, code = create_login_challenge(db_session, user)
    user.is_active = False
    db_session.commit()
    with pytest.raises(OTPError, match="not available"):
        verify_login_challenge(db_session, otp.id, code)


def test_resend_respects_cooldown(db_session, user, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_COOLDOWN_SECONDS", 60)
    otp, _ = create_login_challenge(db_session, user)
    db_session.commit()
    with pytest.raises(OTPError, match="Please wait") as exc:
        resend_login_challenge(db_session, otp.id)
    assert exc.value.status_code == 429


def test_resend_issues_new_code_and_old_one_stops_working(db_session, user):
    otp, old_code = create_login_challenge(db_session, user)
    otp.last_sent_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    otp.attempts = 2
    db_session.commit()

    same, new_code = resend_login_challenge(db_session, otp.id)
    db_session.commit()
    assert same.id == otp.id and same.resend_count == 1 and same.attempts == 0
    if new_code != old_code:
        with pytest.raises(OTPError):
            verify_login_challenge(db_session, otp.id, old_code)
    assert verify_login_challenge(db_session, otp.id, new_code).id == user.id


def test_resend_limit(db_session, user):
    otp, _ = create_login_challenge(db_session, user)
    otp.resend_count = MAX_RESENDS
    otp.last_sent_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.commit()
    with pytest.raises(OTPError, match="Resend limit") as exc:
        resend_login_challenge(db_session, otp.id)
    assert exc.value.status_code == 429


def test_user_deletion_cascades_to_challenges(db_session, user):
    otp, _ = create_login_challenge(db_session, user)
    db_session.commit()
    otp_id = otp.id
    db_session.delete(user)
    db_session.commit()
    db_session.expire_all()
    assert db_session.get(LoginOTP, otp_id) is None


# ------------------------------------------------------------------------------
# HTTP routes
# ------------------------------------------------------------------------------
def test_login_sends_email_with_code(client, user):
    challenge, code = _start_login(client, user)
    assert len(code) == settings.OTP_LENGTH
    assert challenge["resend_available_in"] == settings.OTP_RESEND_COOLDOWN_SECONDS
    assert user.email.split("@")[1] in challenge["email_hint"]


def test_wrong_password_sends_no_email(client, user):
    before = count_emails_to(user.email)
    resp = client.post("/auth/login", json={"username": user.username, "password": "WrongPass123!"})
    assert resp.status_code == 401
    assert count_emails_to(user.email) == before


def test_inactive_user_cannot_start_login(client, db_session, user):
    user.is_active = False
    db_session.commit()
    resp = client.post("/auth/login", json={"username": user.username, "password": PASSWORD})
    assert resp.status_code == 401


def test_verify_route_success_and_token_works(client, user):
    challenge, code = _start_login(client, user)
    resp = client.post("/auth/verify-otp", json={"challenge_id": challenge["challenge_id"], "otp": code})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    listed = client.get("/calculations", headers={"Authorization": f"Bearer {token}"})
    assert listed.status_code == 200


def test_verify_route_wrong_code(client, user):
    challenge, code = _start_login(client, user)
    resp = client.post("/auth/verify-otp",
                       json={"challenge_id": challenge["challenge_id"], "otp": wrong_code(code)})
    assert resp.status_code == 401
    assert "attempts remaining" in resp.json()["detail"]


def test_verify_route_rejects_reuse(client, user):
    challenge, code = _start_login(client, user)
    payload = {"challenge_id": challenge["challenge_id"], "otp": code}
    assert client.post("/auth/verify-otp", json=payload).status_code == 200
    assert client.post("/auth/verify-otp", json=payload).status_code == 401


def test_verify_route_validation_error(client):
    resp = client.post("/auth/verify-otp", json={"challenge_id": str(uuid.uuid4()), "otp": "abc"})
    assert resp.status_code == 422


def test_resend_route(client, user, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_COOLDOWN_SECONDS", 0)
    challenge, _ = _start_login(client, user)
    before = count_emails_to(user.email)
    resp = client.post("/auth/resend-otp", json={"challenge_id": challenge["challenge_id"]})
    assert resp.status_code == 200, resp.text
    assert resp.json()["challenge_id"] == challenge["challenge_id"]
    new_code = latest_otp_for(user.email, after_count=before)
    ok = client.post("/auth/verify-otp", json={"challenge_id": challenge["challenge_id"], "otp": new_code})
    assert ok.status_code == 200


def test_resend_route_cooldown(client, user, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_COOLDOWN_SECONDS", 60)
    challenge, _ = _start_login(client, user)
    resp = client.post("/auth/resend-otp", json={"challenge_id": challenge["challenge_id"]})
    assert resp.status_code == 429


def test_login_returns_503_when_email_fails(client, user, monkeypatch):
    def boom(*args, **kwargs):
        raise EmailDeliveryError("Could not send email. Please try again later.")

    monkeypatch.setattr(otp_module, "send_email", boom)
    resp = client.post("/auth/login", json={"username": user.username, "password": PASSWORD})
    assert resp.status_code == 503


def test_resend_returns_503_when_email_fails(client, user, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_COOLDOWN_SECONDS", 0)
    challenge, _ = _start_login(client, user)

    def boom(*args, **kwargs):
        raise EmailDeliveryError("Could not send email. Please try again later.")

    monkeypatch.setattr(otp_module, "send_email", boom)
    resp = client.post("/auth/resend-otp", json={"challenge_id": challenge["challenge_id"]})
    assert resp.status_code == 503


def test_last_login_set_only_after_otp(client, db_session, user):
    challenge, code = _start_login(client, user)
    db_session.refresh(user)
    assert user.last_login is None
    client.post("/auth/verify-otp", json={"challenge_id": challenge["challenge_id"], "otp": code})
    db_session.refresh(user)
    assert user.last_login is not None
