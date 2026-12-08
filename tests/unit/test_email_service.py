# tests/unit/test_email_service.py
"""Unit tests for the email service (SMTP is mocked; the outbox uses a temp dir)."""
import json
import smtplib
from unittest.mock import patch

import pytest

from app.core.config import settings
from app.services import email as email_service
from app.services.email import EmailDeliveryError, build_message, outbox_path, send_email


@pytest.fixture
def temp_outbox(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_OUTBOX_DIR", str(tmp_path / "box"))
    monkeypatch.setattr(settings, "SMTP_HOST", None)
    return tmp_path / "box" / "emails.jsonl"


@pytest.fixture
def smtp_settings(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "mailer")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "secret")
    monkeypatch.setattr(settings, "SMTP_USE_TLS", True)
    monkeypatch.setattr(settings, "SMTP_USE_SSL", False)


def test_build_message_with_html_alternative():
    msg = build_message("to@example.com", "Hello", "plain body", "<b>html</b>")
    assert msg["To"] == "to@example.com"
    assert msg["Subject"] == "Hello"
    assert msg["From"] == settings.EMAIL_FROM
    assert msg.is_multipart()
    bodies = [part.get_content() for part in msg.iter_parts()]
    assert any("plain body" in b for b in bodies) and any("<b>html</b>" in b for b in bodies)


def test_build_message_plain_only():
    msg = build_message("to@example.com", "Hi", "just text")
    assert not msg.is_multipart()
    assert "just text" in msg.get_content()


def test_outbox_fallback_appends_json_lines(temp_outbox):
    assert send_email("a@example.com", "S1", "body one") == "outbox"
    assert send_email("b@example.com", "S2", "body two", "<p>x</p>") == "outbox"
    assert outbox_path() == temp_outbox
    lines = [json.loads(l) for l in temp_outbox.read_text().splitlines()]
    assert [l["to"] for l in lines] == ["a@example.com", "b@example.com"]
    assert lines[0]["subject"] == "S1" and lines[0]["body"] == "body one"
    assert "sent_at" in lines[0]


def test_smtp_starttls_and_login(smtp_settings):
    with patch.object(email_service.smtplib, "SMTP") as smtp_cls:
        server = smtp_cls.return_value
        assert send_email("to@example.com", "Subj", "Body") == "smtp"
    smtp_cls.assert_called_once_with("smtp.example.com", 587, timeout=15)
    server.starttls.assert_called_once()
    server.login.assert_called_once_with("mailer", "secret")
    server.send_message.assert_called_once()


def test_smtp_ssl_without_login(smtp_settings, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_USE_SSL", True)
    monkeypatch.setattr(settings, "SMTP_PORT", 465)
    monkeypatch.setattr(settings, "SMTP_USERNAME", None)
    with patch.object(email_service.smtplib, "SMTP_SSL") as ssl_cls:
        server = ssl_cls.return_value
        assert send_email("to@example.com", "Subj", "Body") == "smtp"
    assert ssl_cls.call_args.args[:2] == ("smtp.example.com", 465)
    server.starttls.assert_not_called()
    server.login.assert_not_called()
    server.send_message.assert_called_once()


@pytest.mark.parametrize("error", [smtplib.SMTPAuthenticationError(535, b"bad"), OSError("unreachable")])
def test_smtp_failure_raises_delivery_error(smtp_settings, error):
    with patch.object(email_service.smtplib, "SMTP", side_effect=error):
        with pytest.raises(EmailDeliveryError, match="Could not send email"):
            send_email("to@example.com", "Subj", "Body")
