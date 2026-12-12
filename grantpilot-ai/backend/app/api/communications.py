"""Funder follow-up email — requires approved send_funder_email token."""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field

from app.deps import CurrentContext, DbSession, write_audit
from app.models import FundingOpportunity
from app.services.email import send_email
from app.workflow import consume_approval_for_external_action, get_org_application

router = APIRouter(prefix="/api/v1/communications", tags=["communications"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class FollowUpEmailIn(BaseModel):
    application_id: str
    to_email: EmailStr
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=20000)
    reply_to: EmailStr | None = None


@router.post("/follow-up")
async def send_follow_up(body: FollowUpEmailIn, ctx: CurrentContext, db: DbSession):
    """Send follow-up only after founder-approved token for send_funder_email."""
    if not _EMAIL_RE.match(str(body.to_email)):
        raise HTTPException(status_code=400, detail="Invalid recipient email")

    app = await get_org_application(db, body.application_id, ctx["organisation_id"])
    opp = await db.get(FundingOpportunity, app.opportunity_id)

    token = await consume_approval_for_external_action(
        db,
        application_id=app.id,
        organisation_id=ctx["organisation_id"],
        action="send_funder_email",
    )

    # Safety: never claim submission in automated voice
    subject = body.subject.strip()
    if "submitted on your behalf" in subject.lower():
        raise HTTPException(status_code=400, detail="Subject must not claim automated submission")

    footer = (
        "\n\n---\nSent via GrantPilot with explicit founder approval. "
        "This message does not bypass funder portal requirements."
    )
    if opp:
        footer += f"\nOpportunity reference: {opp.title}"

    try:
        result = send_email(
            to_addresses=[str(body.to_email)],
            subject=subject,
            body_text=body.body.strip() + footer,
            reply_to=str(body.reply_to) if body.reply_to else None,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Email send failed: {exc}") from exc

    await write_audit(
        db,
        "communication.follow_up",
        ctx["organisation_id"],
        ctx["user_id"],
        f"to={body.to_email};message_id={result.message_id};token={token.id};dry_run={result.dry_run}",
    )
    await db.commit()

    return {
        "status": "sent" if not result.dry_run else "dry_run",
        "message_id": result.message_id,
        "to": result.to_addresses,
        "subject": result.subject,
        "approval_token_id": token.id,
        "application_id": app.id,
    }
