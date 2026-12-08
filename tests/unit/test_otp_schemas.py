# tests/unit/test_otp_schemas.py
"""Unit tests for the two-step login request schemas."""
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.otp import OTPResendRequest, OTPVerifyRequest


@pytest.mark.parametrize("raw, expected", [("123456", "123456"), (" 123 456 ", "123456")])
def test_otp_verify_normalises_code(raw, expected):
    assert OTPVerifyRequest(challenge_id=uuid4(), otp=raw).otp == expected


@pytest.mark.parametrize("raw", ["12a456", 123456, "", "12"])
def test_otp_verify_rejects_bad_codes(raw):
    with pytest.raises(ValidationError):
        OTPVerifyRequest(challenge_id=uuid4(), otp=raw)


def test_otp_requests_require_uuid():
    with pytest.raises(ValidationError):
        OTPResendRequest(challenge_id="nope")
    with pytest.raises(ValidationError):
        OTPVerifyRequest(challenge_id="nope", otp="123456")
