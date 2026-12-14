"""Funder follow-up email — requires approved send_funder_email token."""
from __future__ import annotations

import os
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field

from app.deps import CurrentContext, DbSession, write_audit
from app.models import FundingOpportunity
from app.services.email import send_email
from app.services.notifications import build_follow_up_payload, communication_content_digest
from app.workflow import consume_approval_for_external_action, get_org_application

router = APIRouter(prefix="/api/v1/communications", tags=["communications"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class FollowUpEmailIn(BaseModel):
    application_id: str
    to_email: EmailStr
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=20000)
    reply_to: EmailStr | None = None
    # When true and Redis/Celery available, enqueue after token consume
    use_queue: bool = False


@router.post("/follow-up")
async def send_follow_up(body: FollowUpEmailIn, ctx: CurrentContext, db: DbSession):
    """Send follow-up only after founder-approved token for send_funder_email."""
    if not _EMAIL_RE.match(str(body.to_email)):
        raise HTTPException(status_code=400, detail="Invalid recipient email")

    app = await get_org_application(db, body.application_id, ctx["organisation_id"])
    opp = await db.get(FundingOpportunity, app.opportunity_id)

    subject = body.subject.strip()
    if "submitted on your behalf" in subject.lower():
        raise HTTPException(status_code=400, detail="Subject must not claim automated submission")

    footer = (
        "\n\n---\nSent via GrantPilot with explicit founder approval. "
        "This message does not bypass funder portal requirements."
    )
    if opp:
        footer += f"\nOpportunity reference: {opp.title}"

    body_text = body.body.strip() + footer
    reply_to = str(body.reply_to) if body.reply_to else None
    to_addresses = [str(body.to_email)]
    content_digest = communication_content_digest(to_addresses, subject, body_text)

    # Atomic consume bound to exact recipient/subject/body digest
    token = await consume_approval_for_external_action(
        db,
        application_id=app.id,
        organisation_id=ctx["organisation_id"],
        action="send_funder_email",
        content_digest=content_digest,
    )

    queued = False
    queue_id = None
    if body.use_queue and os.getenv("GRANTPILOT_REDIS_URL"):
        try:
            from app.workers import send_communication

            payload = build_follow_up_payload(
                to_addresses=to_addresses,
                subject=subject,
                body=body_text,
                reply_to=reply_to,
                approval_token_id=token.id,
                application_id=app.id,
                organisation_id=ctx["organisation_id"],
            )
            async_result = send_communication.delay(payload)
            queued = True
            queue_id = str(async_result.id)
            result_status = "queued"
            message_id = None
            dry_run = None
        except Exception:
            queued = False

    if not queued:
        try:
            result = send_email(
                to_addresses=to_addresses,
                subject=subject,
                body_text=body_text,
                reply_to=reply_to,
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=f"Email send failed: {exc}") from exc
        result_status = "sent" if not result.dry_run else "dry_run"
        message_id = result.message_id
        dry_run = result.dry_run

    await write_audit(
        db,
        "communication.follow_up",
        ctx["organisation_id"],
        ctx["user_id"],
        f"to={body.to_email};status={result_status};token={token.id};digest={content_digest[:16]};queue={queue_id or ''}",
    )
    await db.commit()

    return {
        "status": result_status,
        "message_id": message_id,
        "queued": queued,
        "queue_id": queue_id,
        "to": to_addresses,
        "subject": subject,
        "approval_token_id": token.id,
        "approval_token_status": "consumed",
        "content_digest": content_digest,
        "application_id": app.id,
        "dry_run": dry_run,
    }
