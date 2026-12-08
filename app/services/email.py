# app/services/email.py
"""
Email delivery service.

Two backends are supported, selected by configuration:

* **SMTP** - used when ``SMTP_HOST`` is set (e.g. Gmail with an app password,
  SendGrid, Mailgun). Supports STARTTLS (``SMTP_USE_TLS``) or implicit SSL
  (``SMTP_USE_SSL``).
* **Outbox (development fallback)** - used when ``SMTP_HOST`` is empty. The
  message is logged and appended as one JSON line to
  ``<EMAIL_OUTBOX_DIR>/emails.jsonl``. This keeps the app usable locally and
  lets the automated tests read the one-time codes they need.
"""

import json
import logging
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

OUTBOX_FILENAME = "emails.jsonl"


class EmailDeliveryError(Exception):
    """Raised when an email could not be delivered."""


def outbox_path() -> Path:
    """Return the path of the development outbox file."""
    return Path(settings.EMAIL_OUTBOX_DIR) / OUTBOX_FILENAME


def build_message(to: str, subject: str, text: str, html: Optional[str] = None) -> EmailMessage:
    """Build a MIME email with a plain-text body and an optional HTML alternative."""
    msg = EmailMessage()
    msg["From"] = settings.EMAIL_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def _send_smtp(msg: EmailMessage) -> None:
    context = ssl.create_default_context()
    if settings.SMTP_USE_SSL:
        server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, context=context, timeout=15)
    else:
        server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15)
    with server:
        if settings.SMTP_USE_TLS and not settings.SMTP_USE_SSL:
            server.starttls(context=context)
        if settings.SMTP_USERNAME:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
        server.send_message(msg)


def _write_outbox(to: str, subject: str, text: str) -> None:
    path = outbox_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "to": to,
        "subject": subject,
        "body": text,
        "sent_at": datetime.now(timezone.utc).isoformat(),
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def send_email(to: str, subject: str, text: str, html: Optional[str] = None) -> str:
    """
    Send an email using the configured backend.

    Returns:
        str: ``"smtp"`` or ``"outbox"`` - the backend that handled the message.

    Raises:
        EmailDeliveryError: If the SMTP server rejects or cannot be reached.
    """
    if settings.SMTP_HOST:
        try:
            _send_smtp(build_message(to, subject, text, html))
        except (smtplib.SMTPException, OSError) as exc:
            logger.error("SMTP delivery to %s failed: %s", to, exc)
            raise EmailDeliveryError("Could not send email. Please try again later.") from exc
        return "smtp"

    logger.warning(
        "SMTP_HOST is not configured; email to %s written to %s instead of being sent.",
        to,
        outbox_path(),
    )
    _write_outbox(to, subject, text)
    return "outbox"
