# tests/unit/test_power_modulus.py
"""Unit tests for the new power and modulus operations (functions, models, schemas)."""
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models.calculation import Calculation, Modulus, Power
from app.operations import modulus, power
from app.schemas.calculation import CalculationBase, CalculationType


# ------------------------------------------------------------------------------
# app.operations
# ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "a, b, expected",
    [(2, 3, 8.0), (2, 0, 1.0), (9, 0.5, 3.0), (2, -1, 0.5), (-2, 3, -8.0), (0, 5, 0.0), (1.5, 2, 2.25)],
)
def test_power_function(a, b, expected):
    assert power(a, b) == pytest.approx(expected)


@pytest.mark.parametrize(
    "a, b, message",
    [
        (0, -1, "zero to a negative power"),
        (-8, 1 / 3, "negative number to a fractional power"),
        (10, 1000, "too large"),
    ],
)
def test_power_function_errors(a, b, message):
    with pytest.raises(ValueError, match=message):
        power(a, b)


@pytest.mark.parametrize(
    "a, b, expected",
    [(10, 3, 1), (17, 5, 2), (-7, 3, 2), (7, -3, -2), (5.5, 2, 1.5), (3, 10, 3)],
)
def test_modulus_function(a, b, expected):
    assert modulus(a, b) == pytest.approx(expected)


def test_modulus_function_by_zero():
    with pytest.raises(ValueError, match="modulus by zero"):
        modulus(5, 0)


# ------------------------------------------------------------------------------
# Models (no database needed)
# ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "inputs, expected",
    [([2, 3], 8), ([2, 3, 2], 64), ([9, 0.5], 3), ([-2, 3], -8), ([5, 0], 1), ([2, -2], 0.25)],
)
def test_power_model(inputs, expected):
    calc = Calculation.create("power", uuid4(), inputs)
    assert isinstance(calc, Power)
    assert calc.get_result() == pytest.approx(expected)


@pytest.mark.parametrize(
    "inputs, message",
    [
        ([0, -1], "zero to a negative power"),
        ([-4, 0.5], "fractional power"),
        ([10, 400], "too large"),
        ([10, 100, 10], "too large"),
        ([2], "at least two numbers"),
        ("2,3", "must be a list"),
    ],
)
def test_power_model_errors(inputs, message):
    calc = Power(user_id=uuid4(), inputs=inputs)
    with pytest.raises(ValueError, match=message):
        calc.get_result()


def test_power_model_non_finite_result():
    calc = Power(user_id=uuid4(), inputs=[float("inf"), 2])
    with pytest.raises(ValueError, match="too large"):
        calc.get_result()


@pytest.mark.parametrize(
    "inputs, expected",
    [([10, 3], 1), ([100, 7, 3], 2), ([-7, 3], 2), ([5.5, 2], 1.5)],
)
def test_modulus_model(inputs, expected):
    calc = Calculation.create("MODULUS", uuid4(), inputs)
    assert isinstance(calc, Modulus)
    assert calc.get_result() == pytest.approx(expected)


@pytest.mark.parametrize(
    "inputs, message",
    [([10, 0], "modulus by zero"), ([10, 3, 0], "modulus by zero"), ([1], "at least two"), (None, "must be a list")],
)
def test_modulus_model_errors(inputs, message):
    calc = Modulus(user_id=uuid4(), inputs=inputs)
    with pytest.raises(ValueError, match=message):
        calc.get_result()


# ------------------------------------------------------------------------------
# Schemas
# ------------------------------------------------------------------------------
def test_new_types_in_enum():
    assert CalculationType.POWER.value == "power"
    assert CalculationType.MODULUS.value == "modulus"


@pytest.mark.parametrize("type_name", ["power", "Power", "MODULUS"])
def test_schema_accepts_new_types(type_name):
    calc = CalculationBase(type=type_name, inputs=[2, 3])
    assert calc.type.value == type_name.lower()


def test_schema_rejects_modulus_by_zero():
    with pytest.raises(ValidationError, match="modulus by zero"):
        CalculationBase(type="modulus", inputs=[10, 0])


def test_schema_rejects_zero_to_negative_power():
    with pytest.raises(ValidationError, match="zero to a negative power"):
        CalculationBase(type="power", inputs=[0, -2])


def test_schema_allows_zero_exponent_and_zero_dividend():
    assert CalculationBase(type="power", inputs=[0, 0]).inputs == [0, 0]
    assert CalculationBase(type="modulus", inputs=[0, 5]).inputs == [0, 5]


def test_schema_error_message_lists_new_types():
    with pytest.raises(ValidationError) as exc:
        CalculationBase(type="root", inputs=[1, 2])
    assert "power" in str(exc.value) and "modulus" in str(exc.value)
