# tests/unit/test_otp_logic.py
"""Unit tests for the pure two-step verification helpers."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.auth.otp import (
    OTPError,
    build_otp_email,
    generate_otp_code,
    hash_otp,
    mask_email,
    otp_matches,
)
from app.core.config import settings


def test_generate_otp_default_length_and_digits():
    for _ in range(50):
        code = generate_otp_code()
        assert len(code) == settings.OTP_LENGTH
        assert code.isdigit()


def test_generate_otp_custom_length():
    assert len(generate_otp_code(8)) == 8


def test_generate_otp_is_zero_padded(monkeypatch):
    monkeypatch.setattr("app.auth.otp.secrets.randbelow", lambda n: 42)
    assert generate_otp_code(6) == "000042"


def test_generate_otp_rejects_short_lengths():
    with pytest.raises(ValueError):
        generate_otp_code(3)


def test_generate_otp_is_random():
    assert len({generate_otp_code() for _ in range(50)}) > 40


def test_hash_is_deterministic_and_not_plaintext():
    cid = uuid4()
    h = hash_otp(cid, "123456")
    assert h == hash_otp(str(cid), "123456")
    assert len(h) == 64 and "123456" not in h


def test_hash_is_bound_to_challenge():
    assert hash_otp(uuid4(), "123456") != hash_otp(uuid4(), "123456")


def test_otp_matches():
    cid = uuid4()
    stored = hash_otp(cid, "654321")
    assert otp_matches(cid, "654321", stored)
    assert not otp_matches(cid, "654320", stored)
    assert not otp_matches(uuid4(), "654321", stored)


@pytest.mark.parametrize(
    "email, expected",
    [
        ("chirag@njit.edu", "c****g@njit.edu"),
        ("ab@example.com", "a*@example.com"),
        ("a@example.com", "a@example.com"),
        ("abc@x.io", "a*c@x.io"),
        ("not-an-email", "***"),
    ],
)
def test_mask_email(email, expected):
    assert mask_email(email) == expected


def test_build_otp_email_contains_code_and_expiry():
    user = SimpleNamespace(first_name="Ada")
    subject, text, html = build_otp_email(user, "987654")
    assert "987654" in subject and "987654" in text and "987654" in html
    assert "Hi Ada" in text
    assert f"{settings.OTP_EXPIRE_MINUTES} minutes" in text
    assert "verification code is: 987654" in text


def test_otp_error_carries_status_and_detail():
    err = OTPError(429, "slow down")
    assert err.status_code == 429 and err.detail == "slow down" and str(err) == "slow down"
