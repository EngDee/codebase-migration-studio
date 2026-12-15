"""Final-email digest + outbox delivery semantics."""
import pytest
import pytest_asyncio

from app.db import Base, SessionLocal, engine, init_db
from app.services.email import clear_dry_run_outbox, get_dry_run_outbox
from app.services.notifications import communication_content_digest
from app.services.outbox import (
    OUTBOX_DELIVERED,
    build_final_funder_message,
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
    # Changing footer changes digest
    other = build_final_funder_message(
        to_email="funder@example.org",
        subject="Hello",
        user_body="Body text here.",
        reply_to="founder@example.com",
        opportunity_title="Other Title",
    )
    assert other["content_digest"] != d1


@pytest.mark.asyncio
async def test_outbox_idempotent_and_delivered_once():
    async with SessionLocal() as db:
        final = build_final_funder_message(
            to_email="funder@example.org",
            subject="Question",
            user_body="Please confirm documentation requirements for our application.",
        )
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
        assert r1["status"] in ("delivered", "dry_run")
        assert len(get_dry_run_outbox()) == 1

        r2 = await process_outbox_row(db, row.id)
        await db.commit()
        assert r2["status"] == "already_delivered"
        assert len(get_dry_run_outbox()) == 1

        refreshed = await db.get(type(row), row.id)
        assert refreshed.status == OUTBOX_DELIVERED
