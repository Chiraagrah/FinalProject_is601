# app/schemas/otp.py
"""Schemas for the two-step (email OTP) login flow."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginChallengeResponse(BaseModel):
    """Returned by POST /auth/login once the password is correct."""
    otp_required: bool = Field(True, description="Always true: a code must be verified next")
    challenge_id: UUID = Field(..., description="Pass this to /auth/verify-otp and /auth/resend-otp")
    email_hint: str = Field(..., description="Masked email address the code was sent to")
    expires_at: datetime = Field(..., description="When the code expires")
    resend_available_in: int = Field(..., description="Seconds until a new code can be requested")
    message: str = Field(..., description="Human-readable status")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "otp_required": True,
                "challenge_id": "123e4567-e89b-12d3-a456-426614174000",
                "email_hint": "j******e@example.com",
                "expires_at": "2025-01-01T00:05:00Z",
                "resend_available_in": 30,
                "message": "A verification code was sent to j******e@example.com",
            }
        }
    )


class OTPVerifyRequest(BaseModel):
    """Body for POST /auth/verify-otp."""
    challenge_id: UUID = Field(..., description="challenge_id from /auth/login")
    otp: str = Field(..., min_length=4, max_length=10, description="Numeric code from the email")

    @field_validator("otp", mode="before")
    @classmethod
    def normalise_otp(cls, v):
        if not isinstance(v, str):
            raise ValueError("Verification code must be a string of digits")
        v = v.strip().replace(" ", "")
        if not v.isdigit():
            raise ValueError("Verification code must contain digits only")
        return v

    model_config = ConfigDict(
        json_schema_extra={"example": {"challenge_id": "123e4567-e89b-12d3-a456-426614174000", "otp": "123456"}}
    )


class OTPResendRequest(BaseModel):
    """Body for POST /auth/resend-otp."""
    challenge_id: UUID = Field(..., description="challenge_id from /auth/login")
