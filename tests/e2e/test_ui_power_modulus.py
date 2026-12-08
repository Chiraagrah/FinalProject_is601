# tests/e2e/test_ui_power_modulus.py
"""Playwright: power and modulus on the dashboard, view page and client-side validation."""
import pytest
from playwright.sync_api import Page, expect

from tests.e2e.ui_helpers import ui_login

pytestmark = pytest.mark.e2e


# ------------------------------------------------------------------------------
# Power / modulus
# ------------------------------------------------------------------------------
def test_power_and_modulus_calculations(page: Page, base_url: str, account: dict):
    ui_login(page, base_url, account)

    page.select_option("#calcType", "power")
    expect(page.locator("#calcTypeHint")).to_contain_text("power")
    page.fill("#calcInputs", "2, 10")
    page.click("#calculationForm button[type=submit]")
    expect(page.locator("#successMessage")).to_contain_text("Calculation complete: 1024")

    page.select_option("#calcType", "modulus")
    page.fill("#calcInputs", "17, 5")
    page.click("#calculationForm button[type=submit]")
    expect(page.locator("#successMessage")).to_contain_text("Calculation complete: 2")

    expect(page.locator("#calculationsTable")).to_contain_text("power")
    expect(page.locator("#calculationsTable")).to_contain_text("modulus")


@pytest.mark.parametrize("type_, inputs, message", [
    ("modulus", "10, 0", "Cannot perform modulus by zero"),
    ("power", "0, -2", "Cannot raise zero to a negative power"),
    ("division", "5, 0", "Cannot divide by zero"),
    ("addition", "5", "at least two valid numbers"),
])
def test_dashboard_client_validation(page: Page, base_url: str, account: dict, type_, inputs, message):
    ui_login(page, base_url, account)
    page.select_option("#calcType", type_)
    page.fill("#calcInputs", inputs)
    page.click("#calculationForm button[type=submit]")
    expect(page.locator("#errorMessage")).to_contain_text(message)
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations found")


def test_view_page_shows_power_operator(page: Page, base_url: str, account: dict):
    ui_login(page, base_url, account)
    page.select_option("#calcType", "power")
    page.fill("#calcInputs", "3, 3")
    page.click("#calculationForm button[type=submit]")
    expect(page.locator("#successMessage")).to_contain_text("27")
    page.click("#calculationsTable a:has-text('View')")
    expect(page.locator("#calculationVisual")).to_contain_text("^")
    expect(page.locator("#calculationVisual")).to_contain_text("27")
