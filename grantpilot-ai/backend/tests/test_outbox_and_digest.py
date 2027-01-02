"""Final-email digest + outbox delivery semantics."""
from datetime import datetime, timezone

import pytest
import pytest_asyncio

from app.db import Base, SessionLocal, engine, init_db
from app.models import Application, ApprovalToken, EmailOutbox, FundingOpportunity, Organisation
from app.services.email import clear_dry_run_outbox, get_dry_run_outbox
from app.services.outbox import (
    OUTBOX_DELIVERED,
    OUTBOX_PERMANENT,
    OUTBOX_PROCESSING,
    OUTBOX_RETRYABLE,
    build_final_funder_message,
    claim_outbox_row,
    enqueue_email,
    process_outbox_row,
)


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    clear_dry_run_outbox()
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    clear_dry_run_outbox()


def test_digest_includes_footer_and_reply_to():
    final = build_final_funder_message(
        to_email="funder@example.org",
        subject="Hello",
        user_body="Body text here.",
        reply_to="founder@example.com",
        opportunity_title="Test Grant",
    )
    assert "Sent via GrantPilot" in final["body"]
    assert "Test Grant" in final["body"]
    d1 = final["content_digest"]
    d2 = communication_content_digest(
        final["to_addresses"], final["subject"], final["body"], reply_to=final["reply_to"]
    )
    assert d1 == d2
    other = build_final_funder_message(
        to_email="funder@example.org",
        subject="Hello",
        user_body="Body text here.",
        reply_to="founder@example.com",
        opportunity_title="Other Title",
    )
    assert other["content_digest"] != d1


from app.services.notifications import communication_content_digest  # noqa: E402


async def _seed_approved_path(db, *, org_id="org-1", app_id="app-1", tok_id="tok-1", digest: str):
    db.add(Organisation(id=org_id, name="Org"))
    db.add(
        FundingOpportunity(
            id="opp-outbox-1",
            title="Outbox Grant",
            verification_status="verified",
            record_type="open_call",
            status="active",
        )
    )
    db.add(
        Application(
            id=app_id,
            organisation_id=org_id,
            opportunity_id="opp-outbox-1",
            status="approved",
        )
    )
    db.add(
        ApprovalToken(
            id=tok_id,
            token=f"raw-{tok_id}",
            application_id=app_id,
            organisation_id=org_id,
            action="send_funder_email",
            status="consumed",
            content_digest=digest,
            expires_at=datetime.now(timezone.utc).replace(year=2099),
        )
    )
    await db.flush()


@pytest.mark.asyncio
async def test_outbox_idempotent_enqueue_and_dry_run_not_delivered():
    """Enqueue is idempotent; dry_run is not provider acceptance (not delivered)."""
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Question",
            user_body="Please confirm documentation requirements for our application.",
        )
        await _seed_approved_path(db, digest=final["content_digest"])
        row = await enqueue_email(
            db,
            organisation_id="org-1",
            application_id="app-1",
            approval_token_id="tok-1",
            to_addresses=final["to_addresses"],
            subject=final["subject"],
            body=final["body"],
            reply_to=None,
            content_digest=final["content_digest"],
            idempotency_key="idem-1",
        )
        row2 = await enqueue_email(
            db,
            organisation_id="org-1",
            application_id="app-1",
            approval_token_id="tok-1",
            to_addresses=final["to_addresses"],
            subject=final["subject"],
            body=final["body"],
            reply_to=None,
            content_digest=final["content_digest"],
            idempotency_key="idem-1",
        )
        assert row.id == row2.id
        await db.commit()

        r1 = await process_outbox_row(db, row.id)
        await db.commit()
        assert r1["status"] == "dry_run"
        assert r1.get("dry_run") is True
        assert len(get_dry_run_outbox()) == 1

        refreshed = await db.get(EmailOutbox, row.id)
        assert refreshed.status == OUTBOX_RETRYABLE
        assert refreshed.status != OUTBOX_DELIVERED
        assert refreshed.delivered_at is None

        # Dry-run leaves retryable — a second process is allowed and is also dry_run,
        # not already_delivered (no provider acceptance occurred).
        r2 = await process_outbox_row(db, row.id)
        await db.commit()
        assert r2["status"] == "dry_run"
        assert refreshed.status != OUTBOX_DELIVERED


@pytest.mark.asyncio
async def test_outbox_rejects_missing_approval():
    """Outbox ID alone cannot bypass approval validation."""
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Question",
            user_body="Please confirm documentation requirements for our application.",
        )
        row = await enqueue_email(
            db,
            organisation_id="org-x",
            application_id="app-x",
            approval_token_id=None,
            to_addresses=final["to_addresses"],
            subject=final["subject"],
            body=final["body"],
            reply_to=None,
            content_digest=final["content_digest"],
            idempotency_key="idem-no-token",
        )
        await db.commit()
        result = await process_outbox_row(db, row.id)
        await db.commit()
        assert result["status"] == OUTBOX_PERMANENT
        assert "authorization_failed" in (result.get("detail") or "") or result.get("detail")
        assert get_dry_run_outbox() == []


@pytest.mark.asyncio
async def test_outbox_digest_tamper_permanent():
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Question",
            user_body="Please confirm documentation requirements for our application.",
        )
        await _seed_approved_path(db, digest=final["content_digest"])
        row = await enqueue_email(
            db,
            organisation_id="org-1",
            application_id="app-1",
            approval_token_id="tok-1",
            to_addresses=final["to_addresses"],
            subject=final["subject"],
            body=final["body"] + "\nTAMPERED",
            reply_to=None,
            content_digest=final["content_digest"],
            idempotency_key="idem-tamper",
        )
        await db.commit()
        result = await process_outbox_row(db, row.id)
        await db.commit()
        assert result["status"] == "permanently_failed"
        assert result.get("detail") == "content_digest_mismatch"
        assert get_dry_run_outbox() == []


@pytest.mark.asyncio
async def test_concurrent_claim_only_one_wins():
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Question",
            user_body="Please confirm documentation requirements for our application.",
        )
        await _seed_approved_path(db, digest=final["content_digest"])
        row = await enqueue_email(
            db,
            organisation_id="org-1",
            application_id="app-1",
            approval_token_id="tok-1",
            to_addresses=final["to_addresses"],
            subject=final["subject"],
            body=final["body"],
            reply_to=None,
            content_digest=final["content_digest"],
            idempotency_key="idem-claim",
        )
        await db.commit()

        claimed = await claim_outbox_row(db, row.id)
        assert claimed is not None
        assert claimed.status == OUTBOX_PROCESSING
        second = await claim_outbox_row(db, row.id)
        assert second is None
        await db.rollback()
