"""Outbound email — never send funder mail without workflow approval (enforced by callers)."""
from __future__ import annotations

import smtplib
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage

from app.config import get_settings

# In-process dry-run outbox for tests/assertions
_DRY_RUN_OUTBOX: list["EmailResult"] = []


@dataclass
class EmailResult:
    message_id: str
    to_addresses: list[str]
    subject: str
    dry_run: bool
    accepted: list[str] = field(default_factory=list)


def clear_dry_run_outbox() -> None:
    _DRY_RUN_OUTBOX.clear()


def get_dry_run_outbox() -> list[EmailResult]:
    return list(_DRY_RUN_OUTBOX)


def send_email(
    *,
    to_addresses: list[str],
    subject: str,
    body_text: str,
    reply_to: str | None = None,
) -> EmailResult:
    if not to_addresses:
        raise ValueError("At least one recipient is required")
    if not subject.strip():
        raise ValueError("Subject is required")
    if not body_text.strip():
        raise ValueError("Body is required")

    settings = get_settings()
    message_id = f"<{uuid.uuid4()}@grantpilot.local>"

    msg = EmailMessage()
    msg["Subject"] = subject.strip()[:200]
    msg["From"] = settings.GRANTPILOT_SMTP_FROM
    msg["To"] = ", ".join(to_addresses)
    msg["Message-ID"] = message_id
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body_text)

    if settings.GRANTPILOT_SMTP_DRY_RUN:
        result = EmailResult(
            message_id=message_id,
            to_addresses=list(to_addresses),
            subject=subject.strip()[:200],
            dry_run=True,
            accepted=list(to_addresses),
        )
        _DRY_RUN_OUTBOX.append(result)
        return result

    with smtplib.SMTP(settings.GRANTPILOT_SMTP_HOST, settings.GRANTPILOT_SMTP_PORT, timeout=30) as smtp:
        if settings.GRANTPILOT_SMTP_USE_TLS:
            smtp.starttls()
        if settings.GRANTPILOT_SMTP_USERNAME and settings.GRANTPILOT_SMTP_PASSWORD:
            smtp.login(settings.GRANTPILOT_SMTP_USERNAME, settings.GRANTPILOT_SMTP_PASSWORD)
        refused = smtp.send_message(msg)

    accepted = [a for a in to_addresses if a not in refused]
    return EmailResult(
        message_id=message_id,
        to_addresses=list(to_addresses),
        subject=subject.strip()[:200],
        dry_run=False,
        accepted=accepted,
    )
