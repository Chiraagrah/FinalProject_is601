# tests/unit/test_profile_schemas.py
"""Unit tests for the profile and password-change schemas."""
import pytest
from pydantic import ValidationError

from app.schemas.user import PasswordUpdate, UserUpdate, validate_password_strength


@pytest.mark.parametrize(
    "password, message",
    [
        ("Sh0rt!", "at least 8 characters"),
        ("lowercase1!", "uppercase"),
        ("UPPERCASE1!", "lowercase"),
        ("NoDigitsHere!", "digit"),
        ("NoSpecial123", "special character"),
    ],
)
def test_password_strength_rules(password, message):
    with pytest.raises(ValueError, match=message):
        validate_password_strength(password)


def test_password_strength_accepts_strong_password():
    assert validate_password_strength("GoodPass123!") == "GoodPass123!"


def test_password_update_valid():
    pu = PasswordUpdate(current_password="OldPass123!", new_password="NewPass123!",
                        confirm_new_password="NewPass123!")
    assert pu.new_password == "NewPass123!"


def test_password_update_mismatch():
    with pytest.raises(ValidationError, match="do not match"):
        PasswordUpdate(current_password="OldPass123!", new_password="NewPass123!",
                       confirm_new_password="Different123!")


def test_password_update_same_as_current():
    with pytest.raises(ValidationError, match="different from current"):
        PasswordUpdate(current_password="SamePass123!", new_password="SamePass123!",
                       confirm_new_password="SamePass123!")


def test_password_update_weak_new_password():
    with pytest.raises(ValidationError, match="special character"):
        PasswordUpdate(current_password="OldPass123!", new_password="WeakPass123",
                       confirm_new_password="WeakPass123")


def test_user_update_all_optional():
    assert UserUpdate().model_dump(exclude_unset=True) == {}


def test_user_update_validates_fields():
    with pytest.raises(ValidationError):
        UserUpdate(email="not-an-email")
    with pytest.raises(ValidationError):
        UserUpdate(username="ab")
    with pytest.raises(ValidationError):
        UserUpdate(first_name="")


def test_user_update_accepts_current_password():
    u = UserUpdate(email="new@example.com", current_password="Secret123!")
    assert u.current_password == "Secret123!"
