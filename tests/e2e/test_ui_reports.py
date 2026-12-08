# tests/e2e/test_ui_reports.py
"""Playwright: the "Your Stats" report on the dashboard."""
import pytest
from playwright.sync_api import Page, expect

from tests.e2e.ui_helpers import ui_login

pytestmark = pytest.mark.e2e


def test_stats_start_empty(page: Page, base_url: str, account: dict):
    ui_login(page, base_url, account)
    expect(page.locator("#statTotal")).to_have_text("0")
    expect(page.locator("#statMostUsed")).to_have_text("\u2013")
    expect(page.locator("#statLastUsed")).to_have_text("No calculations yet")


def test_stats_update_after_calculations(page: Page, base_url: str, account: dict):
    ui_login(page, base_url, account)
    expect(page.locator("#statTotal")).to_have_text("0")

    page.select_option("#calcType", "power")
    expect(page.locator("#calcTypeHint")).to_contain_text("power")
    page.fill("#calcInputs", "2, 10")
    page.click("#calculationForm button[type=submit]")
    expect(page.locator("#successMessage")).to_contain_text("Calculation complete: 1024")

    page.select_option("#calcType", "modulus")
    page.fill("#calcInputs", "17, 5")
    page.click("#calculationForm button[type=submit]")
    expect(page.locator("#successMessage")).to_contain_text("Calculation complete: 2")

    expect(page.locator("#statTotal")).to_have_text("2")
    expect(page.locator("#statBreakdown [data-type=power] .stat-count")).to_have_text("1")
    expect(page.locator("#statBreakdown [data-type=modulus] .stat-count")).to_have_text("1")
    expect(page.locator("#statAvgOperands")).to_have_text("2")
    expect(page.locator("#calculationsTable")).to_contain_text("power")
    expect(page.locator("#calculationsTable")).to_contain_text("modulus")




def test_stats_update_after_delete(page: Page, base_url: str, account: dict):
    ui_login(page, base_url, account)
    page.fill("#calcInputs", "1, 2")
    page.click("#calculationForm button[type=submit]")
    expect(page.locator("#statTotal")).to_have_text("1")

    page.once("dialog", lambda dialog: dialog.accept())
    page.click(".delete-calc")
    expect(page.locator("#successMessage")).to_contain_text("deleted")
    expect(page.locator("#statTotal")).to_have_text("0")
