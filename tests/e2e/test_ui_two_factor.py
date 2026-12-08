# tests/e2e/test_ui_two_factor.py
"""Playwright: register, then two-step login (password -> emailed code -> dashboard)."""
import re
from uuid import uuid4

import pytest
import requests
from playwright.sync_api import Page, expect

from tests.e2e.ui_helpers import PASSWORD, submit_password_step, ui_login
from tests.helpers import count_emails_to, latest_otp_for, wrong_code

pytestmark = pytest.mark.e2e


# ------------------------------------------------------------------------------
# Two-step login
# ------------------------------------------------------------------------------
def test_register_then_two_step_login(page: Page, base_url: str):
    suffix = uuid4().hex[:8]
    email, username = f"reg_{suffix}@example.com", f"reg_{suffix}"
    page.goto(f"{base_url}/register")
    page.fill("#username", username)
    page.fill("#email", email)
    page.fill("#first_name", "Reg")
    page.fill("#last_name", "Ister")
    page.fill("#password", PASSWORD)
    page.fill("#confirm_password", PASSWORD)
    page.click("button[type=submit]")
    expect(page).to_have_url(re.compile(r"/login"), timeout=10000)

    ui_login(page, base_url, {"username": username, "email": email})
    expect(page.locator("#layoutUserWelcome")).to_contain_text(username)


def test_otp_step_shows_masked_email_and_no_token_yet(page: Page, base_url: str, account: dict):
    submit_password_step(page, base_url, account["username"], PASSWORD)
    expect(page.locator("#otpForm")).to_be_visible()
    expect(page.locator("#loginForm")).to_be_hidden()
    hint = page.locator("#otpEmailHint").inner_text()
    assert "*" in hint and hint.endswith("@example.com")
    expect(page.locator("#resendOtpBtn")).to_be_disabled()
    assert page.evaluate("localStorage.getItem('access_token')") is None


def test_wrong_otp_shows_error_then_correct_otp_logs_in(page: Page, base_url: str, account: dict):
    before = count_emails_to(account["email"])
    submit_password_step(page, base_url, account["username"], PASSWORD)
    expect(page.locator("#otpForm")).to_be_visible()
    code = latest_otp_for(account["email"], after_count=before)

    page.fill("#otp", wrong_code(code))
    page.click("#verifyOtpBtn")
    expect(page.locator("#errorMessage")).to_contain_text("Invalid verification code")
    expect(page).to_have_url(re.compile(r"/login"))

    page.fill("#otp", code)
    page.click("#verifyOtpBtn")
    expect(page).to_have_url(re.compile(r"/dashboard$"), timeout=10000)


def test_otp_client_side_validation(page: Page, base_url: str, account: dict):
    submit_password_step(page, base_url, account["username"], PASSWORD)
    expect(page.locator("#otpForm")).to_be_visible()
    page.fill("#otp", "12ab")           # letters are stripped as you type
    assert page.input_value("#otp") == "12"
    page.click("#verifyOtpBtn")
    expect(page.locator("#otpFieldError")).to_be_visible()


def test_wrong_password_never_reaches_otp_step(page: Page, base_url: str, account: dict):
    before = count_emails_to(account["email"])
    submit_password_step(page, base_url, account["username"], "WrongPass123!")
    expect(page.locator("#errorMessage")).to_contain_text("Invalid username or password")
    expect(page.locator("#otpForm")).to_be_hidden()
    assert count_emails_to(account["email"]) == before


def test_resend_code(page: Page, base_url: str, account: dict):
    before = count_emails_to(account["email"])
    submit_password_step(page, base_url, account["username"], PASSWORD)
    expect(page.locator("#otpForm")).to_be_visible()
    latest_otp_for(account["email"], after_count=before)

    # cooldown is 2s in tests (tests/conftest.py)
    expect(page.locator("#resendOtpBtn")).to_be_enabled(timeout=5000)
    page.click("#resendOtpBtn")
    expect(page.locator("#successMessage")).to_contain_text("new verification code")
    new_code = latest_otp_for(account["email"], after_count=before + 1)
    page.fill("#otp", new_code)
    page.click("#verifyOtpBtn")
    expect(page).to_have_url(re.compile(r"/dashboard$"), timeout=10000)


def test_back_to_password_step(page: Page, base_url: str, account: dict):
    submit_password_step(page, base_url, account["username"], PASSWORD)
    expect(page.locator("#otpForm")).to_be_visible()
    page.click("#backToLogin")
    expect(page.locator("#loginForm")).to_be_visible()
    expect(page.locator("#otpForm")).to_be_hidden()
