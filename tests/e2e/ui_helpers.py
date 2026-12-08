# tests/e2e/ui_helpers.py
"""Browser helpers shared by the Playwright UI tests."""
import re

from playwright.sync_api import Page, expect

from tests.helpers import count_emails_to, latest_otp_for

PASSWORD = "SecurePass123!"


def submit_password_step(page: Page, base_url: str, username: str, password: str) -> None:
    """Fill in and submit step one of the login form (username + password)."""
    page.goto(f"{base_url}/login")
    page.fill("#username", username)
    page.fill("#password", password)
    page.click("#loginForm button[type=submit]")


def ui_login(page: Page, base_url: str, account: dict, password: str = PASSWORD) -> None:
    """Complete the full two-step login in the browser and land on the dashboard."""
    before = count_emails_to(account["email"])
    submit_password_step(page, base_url, account["username"], password)
    expect(page.locator("#otpForm")).to_be_visible()
    page.fill("#otp", latest_otp_for(account["email"], after_count=before))
    page.click("#verifyOtpBtn")
    expect(page).to_have_url(re.compile(r"/dashboard$"), timeout=10000)
