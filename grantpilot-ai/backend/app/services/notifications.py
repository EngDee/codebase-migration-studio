"""In-app style notifications delivered primarily via email (dry-run safe)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Membership, User
from app.services.email import EmailResult, send_email


@dataclass
class NotificationResult:
    channel: str
    status: str
    detail: str
    email: EmailResult | None = None


async def resolve_founder_email(db: AsyncSession, user_id: str | None) -> str | None:
    if not user_id:
        return None
    user = await db.get(User, user_id)
    return user.email if user else None


async def resolve_org_contact_email(db: AsyncSession, organisation_id: str) -> str | None:
    result = await db.execute(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organisation_id == organisation_id)
        .limit(1)
    )
    user = result.scalar_one_or_none()
    return user.email if user else None


async def notify_founder_approval_requested(
    db: AsyncSession,
    *,
    organisation_id: str,
    user_id: str | None,
    application_id: str,
    action: str,
    token_hint: str,
    expires_at: str | None,
    message_preview: dict[str, Any] | None = None,
) -> NotificationResult:
    """Email the requesting founder that an approval token was issued."""
    to_email = await resolve_founder_email(db, user_id)
    if not to_email:
        to_email = await resolve_org_contact_email(db, organisation_id)

    if not to_email:
        return NotificationResult(
            channel="email",
            status="skipped",
            detail="No founder email on file",
        )

    subject = "GrantPilot: approval requested for application action"
    body = (
        "An approval was requested in GrantPilot.\n\n"
        f"Application: {application_id}\n"
        f"Action: {action}\n"
        f"Expires: {expires_at or 'n/a'}\n"
        f"Token (store securely): {token_hint}\n\n"
    )
    if message_preview:
        body += (
            "--- Exact final message to be sent (immutable) ---\n"
            f"To: {message_preview.get('to_email')}\n"
            f"Reply-To: {message_preview.get('reply_to') or '(none)'}\n"
            f"Subject: {message_preview.get('subject')}\n\n"
            f"{message_preview.get('body') or ''}\n"
            "--- End of final message ---\n\n"
        )
    body += (
        "Open GrantPilot → Applications to approve or reject.\n"
        "External submit and funder email stay blocked until you approve.\n"
        "GrantPilot never posts to funder portals automatically.\n"
    )
    email_result = send_email(
        to_addresses=[to_email],
        subject=subject,
        body_text=body,
    )
    return NotificationResult(
        channel="email",
        status="dry_run" if email_result.dry_run else "sent",
        detail=f"notified {to_email}",
        email=email_result,
    )


def notify_founder_approval_decided(
    *,
    to_email: str,
    application_id: str,
    decision: str,
) -> NotificationResult:
    subject = f"GrantPilot: application approval {decision}"
    body = (
        f"Your approval decision was recorded as: {decision}.\n"
        f"Application: {application_id}\n\n"
        "If approved, you may record an external submit or send an approved follow-up.\n"
        "No automated portal posting will occur.\n"
    )
    email_result = send_email(to_addresses=[to_email], subject=subject, body_text=body)
    return NotificationResult(
        channel="email",
        status="dry_run" if email_result.dry_run else "sent",
        detail=f"notified {to_email}",
        email=email_result,
    )


def funder_email_footer(*, opportunity_title: str | None = None) -> str:
    footer = (
        "\n\n---\nSent via GrantPilot with explicit founder approval. "
        "This message does not bypass funder portal requirements."
    )
    if opportunity_title:
        footer += f"\nOpportunity reference: {opportunity_title}"
    return footer


def communication_content_digest(
    to_addresses: list[str],
    subject: str,
    body: str,
    *,
    reply_to: str | None = None,
) -> str:
    """Digest over the complete immutable message (recipients, reply-to, subject, final body)."""
    material = "|".join(
        [
            ",".join(sorted(a.strip().lower() for a in to_addresses)),
            (reply_to or "").strip().lower(),
            (subject or "").strip(),
            (body or "").strip(),
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def build_follow_up_payload(
    *,
    to_addresses: list[str],
    subject: str,
    body: str,
    reply_to: str | None,
    approval_token_id: str,
    application_id: str,
    organisation_id: str,
    outbox_id: str | None = None,
) -> dict[str, Any]:
    digest = communication_content_digest(to_addresses, subject, body, reply_to=reply_to)
    return {
        "action": "send_funder_email",
        "approval_token_id": approval_token_id,
        "application_id": application_id,
        "organisation_id": organisation_id,
        "outbox_id": outbox_id,
        "content_digest": digest,
        "to_addresses": to_addresses,
        "subject": subject,
        "body": body,
        "reply_to": reply_to,
    }
