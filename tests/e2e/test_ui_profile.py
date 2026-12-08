# tests/e2e/test_ui_profile.py
"""Playwright: profile edits and password change with forced re-login."""
import re
from uuid import uuid4

import pytest
import requests
from playwright.sync_api import Page, expect

from tests.e2e.ui_helpers import PASSWORD, submit_password_step, ui_login

pytestmark = pytest.mark.e2e


# ------------------------------------------------------------------------------
# Profile & password change
# ------------------------------------------------------------------------------
def test_profile_requires_login(page: Page, base_url: str):
    page.goto(f"{base_url}/profile")
    expect(page).to_have_url(re.compile(r"/login"))


def test_update_profile(page: Page, base_url: str, account: dict):
    ui_login(page, base_url, account)
    page.click("#navProfile")
    expect(page).to_have_url(re.compile(r"/profile$"))
    expect(page.locator("#username")).to_have_value(account["username"])

    new_username = f"new_{uuid4().hex[:8]}"
    page.fill("#first_name", "Grace")
    page.fill("#username", new_username)
    page.click("#saveProfileBtn")
    expect(page.locator("#successMessage")).to_contain_text("Profile updated")
    expect(page.locator("#layoutUserWelcome")).to_contain_text(new_username)

    page.reload()
    expect(page.locator("#first_name")).to_have_value("Grace")


def test_profile_email_change_needs_password(page: Page, base_url: str, account: dict):
    ui_login(page, base_url, account)
    page.goto(f"{base_url}/profile")
    expect(page.locator("#email")).to_have_value(account["email"])
    page.fill("#email", f"changed_{uuid4().hex[:6]}@example.com")
    expect(page.locator("#emailPasswordGroup")).to_be_visible()
    page.click("#saveProfileBtn")
    expect(page.locator("#errorMessage")).to_contain_text("current password")

    page.fill("#profile_current_password", "WrongPass123!")
    page.click("#saveProfileBtn")
    expect(page.locator("#errorMessage")).to_contain_text("incorrect")


def test_profile_duplicate_username_shows_error(page: Page, base_url: str, account: dict):
    other = f"taken_{uuid4().hex[:8]}"
    requests.post(f"{base_url}/auth/register", json={
        "first_name": "O", "last_name": "T", "email": f"{other}@example.com", "username": other,
        "password": PASSWORD, "confirm_password": PASSWORD})
    ui_login(page, base_url, account)
    page.goto(f"{base_url}/profile")
    expect(page.locator("#username")).to_have_value(account["username"])
    page.fill("#username", other)
    page.click("#saveProfileBtn")
    expect(page.locator("#errorMessage")).to_contain_text("already exists")


def test_change_password_then_relogin(page: Page, base_url: str, account: dict):
    new_password = "Changed456!"
    ui_login(page, base_url, account)
    page.goto(f"{base_url}/profile")
    expect(page.locator("#username")).to_have_value(account["username"])

    page.fill("#current_password", PASSWORD)
    page.fill("#new_password", new_password)
    expect(page.locator("#reqSpecial")).to_have_attribute("data-ok", "true")
    page.fill("#confirm_new_password", new_password)
    page.click("#changePasswordBtn")

    expect(page).to_have_url(re.compile(r"/login\?reason=password_changed"), timeout=10000)
    expect(page.locator("#successMessage")).to_contain_text("Password changed")

    # old password is rejected
    submit_password_step(page, base_url, account["username"], PASSWORD)
    expect(page.locator("#errorMessage")).to_contain_text("Invalid username or password")

    # new password + emailed code works
    ui_login(page, base_url, account, password=new_password)


def test_change_password_client_validation(page: Page, base_url: str, account: dict):
    ui_login(page, base_url, account)
    page.goto(f"{base_url}/profile")
    expect(page.locator("#username")).to_have_value(account["username"])

    page.fill("#current_password", PASSWORD)
    page.fill("#new_password", "weakpass")
    page.fill("#confirm_new_password", "weakpass")
    page.click("#changePasswordBtn")
    expect(page.locator("#errorMessage")).to_contain_text("does not meet all the requirements")

    page.fill("#new_password", "Strong123!")
    page.fill("#confirm_new_password", "Strong999!")
    expect(page.locator("#passwordMatchError")).to_be_visible()
    page.click("#changePasswordBtn")
    expect(page.locator("#errorMessage")).to_contain_text("do not match")


def test_change_password_wrong_current_from_server(page: Page, base_url: str, account: dict):
    ui_login(page, base_url, account)
    page.goto(f"{base_url}/profile")
    expect(page.locator("#username")).to_have_value(account["username"])
    page.fill("#current_password", "NotMyPass123!")
    page.fill("#new_password", "Strong123!")
    page.fill("#confirm_new_password", "Strong123!")
    page.click("#changePasswordBtn")
    expect(page.locator("#errorMessage")).to_contain_text("Current password is incorrect")
    expect(page).to_have_url(re.compile(r"/profile$"))


def test_nav_links_shown_when_logged_in(page: Page, base_url: str, account: dict):
    page.goto(f"{base_url}/login")
    expect(page.locator("#layoutNav")).to_be_hidden()
    ui_login(page, base_url, account)
    expect(page.locator("#navDashboard")).to_have_attribute("aria-current", "page")
    page.click("#navProfile")
    expect(page.locator("#navProfile")).to_have_attribute("aria-current", "page")
