"""Outbox crash recovery and concurrent dispatch safety."""
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest
import pytest_asyncio

from app.db import Base, SessionLocal, engine, init_db
from app.models import Application, ApprovalToken, EmailOutbox, FundingOpportunity, Organisation
from app.services.email import clear_dry_run_outbox, get_dry_run_outbox
from app.services.outbox import (
    OUTBOX_DELIVERED,
    OUTBOX_PENDING,
    OUTBOX_PERMANENT,
    OUTBOX_PROCESSING,
    OUTBOX_RETRYABLE,
    build_final_funder_message,
    enqueue_email,
    list_dispatch_candidates,
    process_outbox_row,
    reclaim_stale_processing,
)
from app.workers import recover_outbox, send_communication


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    clear_dry_run_outbox()
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    clear_dry_run_outbox()


async def _seed(db, *, org_id="org-1", app_id="app-1", tok_id="tok-1", digest: str):
    db.add(Organisation(id=org_id, name="Org"))
    db.add(
        FundingOpportunity(
            id=f"opp-{org_id}",
            title="Recovery Grant",
            verification_status="verified",
            record_type="open_call",
            status="active",
        )
    )
    db.add(
        Application(
            id=app_id,
            organisation_id=org_id,
            opportunity_id=f"opp-{org_id}",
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
async def test_recovery_after_commit_without_dispatch():
    """API crash after commit / before dispatch: recovery processes pending.

    Under dry-run SMTP, status becomes retryable_failed — not delivered.
    """
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Recovery path",
            user_body="Please confirm documentation requirements for recovery testing.",
        )
        await _seed(db, digest=final["content_digest"])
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
            idempotency_key="idem-recovery",
        )
        await db.commit()
        assert row.status == OUTBOX_PENDING

    out = recover_outbox()
    assert out["status"] == "ok"
    assert out["candidates"] >= 1
    assert len(get_dry_run_outbox()) >= 1

    async with SessionLocal() as db:
        refreshed = await db.get(EmailOutbox, row.id)
        assert refreshed.status == OUTBOX_RETRYABLE
        assert refreshed.status != OUTBOX_DELIVERED
        assert refreshed.delivered_at is None


@pytest.mark.asyncio
async def test_stale_processing_reclaimed_then_sent():
    """Worker crash after claim leaves processing; stale reclaim → retryable → dry_run."""
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Stale reclaim",
            user_body="Please confirm documentation requirements for stale reclaim.",
        )
        await _seed(db, digest=final["content_digest"])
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
            idempotency_key="idem-stale",
        )
        row.status = OUTBOX_PROCESSING
        row.updated_at = datetime.now(timezone.utc) - timedelta(hours=1)
        await db.commit()

    n = 0
    async with SessionLocal() as db:
        n = await reclaim_stale_processing(db)
        await db.commit()
        row2 = await db.get(EmailOutbox, row.id)
        assert row2.status == OUTBOX_RETRYABLE
    assert n == 1

    result = send_communication({"outbox_id": row.id, "organisation_id": "org-1"})
    assert result["status"] == "dry_run"
    assert len(get_dry_run_outbox()) == 1


@pytest.mark.asyncio
async def test_provider_timeout_retryable():
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Timeout path",
            user_body="Please confirm documentation requirements for timeout path.",
        )
        await _seed(db, digest=final["content_digest"])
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
            idempotency_key="idem-timeout",
        )
        await db.commit()

    with mock.patch(
        "app.services.outbox.send_email", side_effect=TimeoutError("smtp timeout")
    ):
        result = send_communication({"outbox_id": row.id, "organisation_id": "org-1"})
    assert result["status"] == OUTBOX_RETRYABLE
    assert get_dry_run_outbox() == []

    result2 = send_communication({"outbox_id": row.id, "organisation_id": "org-1"})
    assert result2["status"] == "dry_run"
    assert len(get_dry_run_outbox()) == 1


@pytest.mark.asyncio
async def test_duplicate_celery_task_delivery():
    """Duplicate tasks both observe dry_run under test SMTP; never already_delivered."""
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Duplicate task",
            user_body="Please confirm documentation requirements for duplicate task.",
        )
        await _seed(db, digest=final["content_digest"])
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
            idempotency_key="idem-dup",
        )
        await db.commit()

    r1 = send_communication({"outbox_id": row.id, "organisation_id": "org-1"})
    r2 = send_communication({"outbox_id": row.id, "organisation_id": "org-1"})
    assert r1["status"] == "dry_run"
    # Second claim succeeds because dry_run stores retryable_failed, not delivered.
    assert r2["status"] in ("dry_run", "not_claimable")
    assert r2["status"] != "already_delivered"
    assert r1["status"] != "delivered"
    assert len(get_dry_run_outbox()) >= 1

    async with SessionLocal() as db:
        refreshed = await db.get(EmailOutbox, row.id)
        assert refreshed.status != OUTBOX_DELIVERED


@pytest.mark.asyncio
async def test_two_recovery_dispatchers_one_claim_path():
    """Two sequential recoveries: first processes pending; second re-processes retryable.

    Dry-run is not terminal delivery, so a second recovery may write another dry-run
    entry. Assert neither marks the row delivered, and at least one dry-run occurred.
    Concurrent claim on the same pending state is covered by claim_outbox_row tests.
    """
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Concurrent recovery",
            user_body="Please confirm documentation requirements for concurrent recovery.",
        )
        await _seed(db, digest=final["content_digest"])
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
            idempotency_key="idem-concurrent",
        )
        await db.commit()

    a = recover_outbox()
    b = recover_outbox()
    assert a["status"] == "ok"
    assert b["status"] == "ok"
    assert len(get_dry_run_outbox()) >= 1

    async with SessionLocal() as db:
        refreshed = await db.get(EmailOutbox, row.id)
        assert refreshed.status == OUTBOX_RETRYABLE
        assert refreshed.status != OUTBOX_DELIVERED


@pytest.mark.asyncio
async def test_wrong_organisation_context_rejected():
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Org mismatch",
            user_body="Please confirm documentation requirements for org mismatch.",
        )
        await _seed(db, digest=final["content_digest"])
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
            idempotency_key="idem-org",
        )
        await db.commit()

    result = send_communication(
        {"outbox_id": row.id, "organisation_id": "org-OTHER"}
    )
    assert result["status"] == OUTBOX_PERMANENT
    assert result.get("detail") == "organisation_context_mismatch"
    assert get_dry_run_outbox() == []


@pytest.mark.asyncio
async def test_list_candidates_finds_pending():
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Candidates",
            user_body="Please confirm documentation requirements for candidate listing.",
        )
        await _seed(db, digest=final["content_digest"])
        await enqueue_email(
            db,
            organisation_id="org-1",
            application_id="app-1",
            approval_token_id="tok-1",
            to_addresses=final["to_addresses"],
            subject=final["subject"],
            body=final["body"],
            reply_to=None,
            content_digest=final["content_digest"],
            idempotency_key="idem-list",
        )
        await db.commit()
        cands = await list_dispatch_candidates(db)
        assert len(cands) == 1
        assert cands[0][1] == "org-1"
