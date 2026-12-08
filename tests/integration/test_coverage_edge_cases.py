# tests/integration/test_coverage_edge_cases.py
"""Edge-case tests for models, schemas, dependencies and database helpers."""
import uuid
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from jose import jwt
from pydantic import ValidationError
from sqlalchemy.orm import Session
from unittest.mock import patch

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.database import get_db
from app.models.calculation import Addition, Calculation, Division, Multiplication, Subtraction
from app.models.user import User
from app.schemas.calculation import CalculationBase, CalculationUpdate
from app.schemas.user import PasswordUpdate, UserCreate

STRONG = "SecurePass123!"


# ------------------------------------------------------------------------------
# database.get_db
# ------------------------------------------------------------------------------
def test_get_db_yields_and_closes_session():
    gen = get_db()
    db = next(gen)
    assert isinstance(db, Session)
    with pytest.raises(StopIteration):
        next(gen)


# ------------------------------------------------------------------------------
# Calculation model
# ------------------------------------------------------------------------------
def test_base_calculation_get_result_not_implemented_and_repr():
    calc = Calculation(user_id=uuid.uuid4(), inputs=[1, 2])
    with pytest.raises(NotImplementedError):
        calc.get_result()
    assert "inputs=[1, 2]" in repr(calc)


@pytest.mark.parametrize("cls", [Addition, Subtraction, Multiplication, Division])
def test_calculation_inputs_must_be_list(cls):
    with pytest.raises(ValueError, match="must be a list"):
        cls(user_id=uuid.uuid4(), inputs="1,2").get_result()


@pytest.mark.parametrize("cls", [Addition, Subtraction, Multiplication, Division])
def test_calculation_needs_two_inputs(cls):
    with pytest.raises(ValueError, match="at least two"):
        cls(user_id=uuid.uuid4(), inputs=[1]).get_result()


# ------------------------------------------------------------------------------
# Calculation schemas
# ------------------------------------------------------------------------------
def test_calculation_base_requires_two_inputs():
    with pytest.raises(ValidationError, match="at least 2 items"):
        CalculationBase(type="addition", inputs=[1])
    # Field(min_items=2) fires first, so exercise the model validator directly
    calc = CalculationBase.model_construct(type="addition", inputs=[1])
    with pytest.raises(ValueError, match="At least two numbers"):
        calc.validate_inputs()


def test_calculation_base_division_by_zero():
    with pytest.raises(ValidationError, match="Cannot divide by zero"):
        CalculationBase(type="division", inputs=[10, 0])


def test_calculation_update_requires_two_inputs():
    with pytest.raises(ValidationError, match="at least 2 items"):
        CalculationUpdate(inputs=[1])
    update = CalculationUpdate.model_construct(inputs=[1])
    with pytest.raises(ValueError, match="At least two numbers"):
        update.validate_inputs()


# ------------------------------------------------------------------------------
# User schemas
# ------------------------------------------------------------------------------
def _user_payload(**overrides):
    data = {
        "first_name": "A",
        "last_name": "B",
        "email": "a@example.com",
        "username": "abc",
        "password": STRONG,
        "confirm_password": STRONG,
    }
    data.update(overrides)
    return data


def test_user_create_valid():
    assert UserCreate(**_user_payload()).username == "abc"


def test_user_create_password_mismatch():
    with pytest.raises(ValidationError, match="Passwords do not match"):
        UserCreate(**_user_payload(confirm_password="Different123!"))


@pytest.mark.parametrize(
    "password, message",
    [
        ("securepass123!", "uppercase"),
        ("SECUREPASS123!", "lowercase"),
        ("SecurePass!!!", "digit"),
        ("SecurePass123", "special character"),
    ],
)
def test_user_create_password_strength(password, message):
    with pytest.raises(ValidationError, match=message):
        UserCreate(**_user_payload(password=password, confirm_password=password))


def test_user_create_password_too_short_validator():
    # Field(min_length=8) rejects short passwords first, so call the validator directly
    user = UserCreate.model_construct(**_user_payload(password="Ab1!", confirm_password="Ab1!"))
    with pytest.raises(ValueError, match="at least 8 characters"):
        user.validate_password_strength()


def test_password_update_valid_and_invalid():
    ok = PasswordUpdate(current_password="OldPass123!", new_password=STRONG, confirm_new_password=STRONG)
    assert ok.new_password == STRONG

    with pytest.raises(ValidationError, match="do not match"):
        PasswordUpdate(current_password="OldPass123!", new_password=STRONG, confirm_new_password="Other123!")

    with pytest.raises(ValidationError, match="must be different"):
        PasswordUpdate(current_password=STRONG, new_password=STRONG, confirm_new_password=STRONG)


# ------------------------------------------------------------------------------
# User model
# ------------------------------------------------------------------------------
def test_user_init_with_hashed_password_and_update():
    user = User(
        first_name="A", last_name="B", email="x@example.com", username="xyz",
        hashed_password="hashed-value",
    )
    assert user.password == "hashed-value"
    assert user.hashed_password == "hashed-value"

    returned = user.update(first_name="Changed")
    assert returned is user
    assert user.first_name == "Changed"
    assert user.updated_at.tzinfo is not None


def test_authenticate_wrong_password_returns_none(db_session):
    suffix = uuid.uuid4().hex[:8]
    User.register(db_session, {
        "first_name": "A", "last_name": "B", "email": f"auth_{suffix}@example.com",
        "username": f"auth_{suffix}", "password": STRONG,
    })
    db_session.commit()
    assert User.authenticate(db_session, f"auth_{suffix}", "WrongPass123!") is None


def test_verify_token_without_sub_returns_none():
    token = jwt.encode({"foo": "bar"}, settings.JWT_SECRET_KEY, algorithm=settings.ALGORITHM)
    assert User.verify_token(token) is None


def test_verify_token_with_non_uuid_sub_returns_none():
    token = jwt.encode({"sub": "not-a-uuid"}, settings.JWT_SECRET_KEY, algorithm=settings.ALGORITHM)
    assert User.verify_token(token) is None


# ------------------------------------------------------------------------------
# auth.dependencies.get_current_user payload variants
# ------------------------------------------------------------------------------
def test_dependency_dict_with_sub_only():
    user_id = uuid.uuid4()
    with patch.object(User, "verify_token", return_value={"sub": str(user_id)}):
        user = get_current_user(token="t")
    assert user.id == user_id
    assert user.username == "unknown"


def test_dependency_uuid_payload():
    user_id = uuid.uuid4()
    with patch.object(User, "verify_token", return_value=user_id):
        user = get_current_user(token="t")
    assert user.id == user_id


def test_dependency_unexpected_payload_type():
    with patch.object(User, "verify_token", return_value="just-a-string"):
        with pytest.raises(HTTPException) as exc:
            get_current_user(token="t")
    assert exc.value.status_code == 401
