"""Funder follow-up email — requires approved send_funder_email token + durable outbox."""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field

from app.deps import CurrentContext, DbSession, write_audit
from app.models import FundingOpportunity
from app.services.opportunity_gate import assert_opportunity_usable
from app.services.outbox import build_final_funder_message, dispatch_outbox_task, enqueue_email
from app.workflow import consume_approval_for_external_action, get_org_application

router = APIRouter(prefix="/api/v1/communications", tags=["communications"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class FollowUpEmailIn(BaseModel):
    application_id: str
    to_email: EmailStr
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=20000)
    reply_to: EmailStr | None = None
    # R4: consume requires exact frozen version binding (no unbound fallback)
    application_version_id: str = Field(min_length=1)
    package_hash: str = Field(min_length=64, max_length=64)
    # retained for API compat; funder email always goes through outbox after commit
    use_queue: bool = True


@router.post("/follow-up")
async def send_follow_up(body: FollowUpEmailIn, ctx: CurrentContext, db: DbSession):
    """Enqueue funder email only after founder-approved token; dispatch after commit.

    Sequence (crash-safe):
    1. Build immutable final message + digest
    2. Consume approval token + insert outbox in same DB transaction
    3. Commit
    4. Dispatch Celery (or inline under GRANTPILOT_ENV=test)
    Recovery beat reclaims pending if step 4 is lost.
    """
    if not _EMAIL_RE.match(str(body.to_email)):
        raise HTTPException(status_code=400, detail="Invalid recipient email")

    app = await get_org_application(db, body.application_id, ctx["organisation_id"])
    opp = await db.get(FundingOpportunity, app.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity missing")
    try:
        assert_opportunity_usable(opp, for_external_action=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if "submitted on your behalf" in body.subject.lower():
        raise HTTPException(status_code=400, detail="Subject must not claim automated submission")

    final = build_final_funder_message(
        to_email=str(body.to_email),
        subject=body.subject,
        user_body=body.body,
        reply_to=str(body.reply_to) if body.reply_to else None,
        opportunity_title=opp.title if opp else None,
    )
    content_digest = final["content_digest"]

    token = await consume_approval_for_external_action(
        db,
        application_id=app.id,
        organisation_id=ctx["organisation_id"],
        action="send_funder_email",
        content_digest=content_digest,
        application_version_id=body.application_version_id,
        package_hash=body.package_hash,
    )

    idem = f"funder-email:{token.id}:{content_digest[:24]}"
    outbox = await enqueue_email(
        db,
        organisation_id=ctx["organisation_id"],
        application_id=app.id,
        approval_token_id=token.id,
        to_addresses=final["to_addresses"],
        subject=final["subject"],
        body=final["body"],
        reply_to=final["reply_to"],
        content_digest=content_digest,
        idempotency_key=idem,
    )

    await write_audit(
        db,
        "communication.follow_up.enqueued",
        ctx["organisation_id"],
        ctx["user_id"],
        f"to={body.to_email};token={token.id};outbox={outbox.id};digest={content_digest[:16]};"
        f"version={token.application_version_id}",
    )
    # CRITICAL: commit token consume + outbox insert before any dispatch/send
    await db.commit()

    dispatch = dispatch_outbox_task(outbox.id, ctx["organisation_id"])

    # Reflect status after inline test dispatch; celery path stays pending until worker
    await db.refresh(outbox)
    inline = dispatch.get("result") or {}
    result_status = inline.get("status") or (
        "queued" if dispatch.get("dispatch") in ("celery", "deferred_recovery") else "unknown"
    )
    message_id = inline.get("message_id")

    await write_audit(
        db,
        "communication.follow_up",
        ctx["organisation_id"],
        ctx["user_id"],
        f"to={body.to_email};status={result_status};token={token.id};outbox={outbox.id};"
        f"dispatch={dispatch.get('dispatch')};digest={content_digest[:16]}",
    )
    await db.commit()
    await db.refresh(outbox)

    return {
        "status": result_status,
        "message_id": message_id,
        "outbox_id": outbox.id,
        "outbox_status": outbox.status,
        "dispatch": dispatch.get("dispatch"),
        "to": final["to_addresses"],
        "subject": final["subject"],
        "approval_token_id": token.id,
        "approval_token_status": "consumed",
        "application_version_id": token.application_version_id,
        "package_hash": token.package_hash,
        "content_digest": content_digest,
        "application_id": app.id,
        "dry_run": inline.get("dry_run"),
    }
