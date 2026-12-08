# tests/helpers.py
"""
Shared helpers for the two-step (email OTP) login in tests.

Emails are written by app.services.email to the outbox configured in
tests/conftest.py; these helpers read the latest code sent to an address.
"""
import json
import re
import time
from typing import Callable, Optional

from app.services.email import outbox_path

CODE_RE = re.compile(r"verification code is: (\d+)")


def read_outbox() -> list:
    path = outbox_path()
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def count_emails_to(email: str) -> int:
    return sum(1 for m in read_outbox() if m["to"].lower() == email.lower())


def latest_otp_for(email: str, timeout: float = 5.0, after_count: int = 0) -> str:
    """
    Return the most recent login code emailed to ``email``.

    ``after_count``: wait until more than this many emails to the address exist
    (use with :func:`count_emails_to` to make sure a *new* code arrived).
    """
    deadline = time.time() + timeout
    while True:
        messages = [m for m in read_outbox() if m["to"].lower() == email.lower()]
        if len(messages) > after_count:
            match = CODE_RE.search(messages[-1]["body"])
            assert match, f"No code in email body: {messages[-1]['body']!r}"
            return match.group(1)
        if time.time() > deadline:
            raise AssertionError(f"No new OTP email for {email} in the outbox")
        time.sleep(0.1)


def wrong_code(code: str) -> str:
    """A code guaranteed to differ from ``code`` (same length)."""
    return str((int(code) + 1) % (10 ** len(code))).zfill(len(code))


def login_with_otp(post: Callable, username: str, password: str, email: str,
                   base_url: str = "") -> dict:
    """
    Run the full two-step login using ``post`` (TestClient.post or requests.post).

    Returns:
        dict: the token response from /auth/verify-otp.
    """
    before = count_emails_to(email)
    step1 = post(f"{base_url}/auth/login", json={"username": username, "password": password})
    assert step1.status_code == 200, step1.text
    challenge = step1.json()
    assert challenge["otp_required"] is True

    code = latest_otp_for(email, after_count=before)
    step2 = post(f"{base_url}/auth/verify-otp",
                 json={"challenge_id": challenge["challenge_id"], "otp": code})
    assert step2.status_code == 200, step2.text
    return step2.json()


def auth_header(token_response: dict) -> dict:
    return {"Authorization": f"Bearer {token_response['access_token']}"}
