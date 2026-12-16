"""PostgreSQL: Celery worker engine lifecycle across sequential tasks.

Reproduces the production concern: each Celery task uses asyncio.run (a new
event loop). Without disposing the worker async engine, asyncpg connections
from a closed loop would be reused and fail.

Simulates one Celery worker process by calling send_communication / recover_outbox
sequentially in-process against grantpilot_worker.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.services.email import clear_dry_run_outbox, get_dry_run_outbox
from app.services.outbox import OUTBOX_DELIVERED, OUTBOX_PERMANENT, build_final_funder_message
from app.workers import recover_outbox, send_communication

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
WORKER_URL = os.getenv("GRANTPILOT_WORKER_DATABASE_URL", "")
SEED_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")

READY = (
    APP_URL.startswith("postgresql")
    and WORKER_URL.startswith("postgresql")
    and SEED_URL.startswith("postgresql")
)

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_{DATABASE,RLS,WORKER}_DATABASE_URL on PostgreSQL",
)


@pytest_asyncio.fixture
async def seed_engine():
    eng = create_async_engine(SEED_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _configure_worker_env(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_WORKER_DATABASE_URL", WORKER_URL)
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    from app.config import get_settings
    from app import db as dbmod

    get_settings.cache_clear()
    dbmod.reset_worker_session_factory()


async def _seed_approved_outbox(seed_engine, *, org_id: str | None = None) -> dict:
    org_id = org_id or str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    tok_id = str(uuid.uuid4())
    opp_id = str(uuid.uuid4())
    outbox_id = str(uuid.uuid4())

    final = build_final_funder_message(
        to_email="funder@example.org",
        subject="Lifecycle sequential",
        user_body="Please confirm documentation requirements for sequential lifecycle testing.",
    )
    digest = final["content_digest"]

    factory = _factory(seed_engine)
    async with factory() as session:
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_id, "name": f"Life Org {org_id[:8]}"},
        )
        await session.execute(
            text(
                """
                INSERT INTO funding_opportunities (
                    id, title, verification_status, record_type, status
                ) VALUES (:id, :title, 'verified', 'open_call', 'active')
                """
            ),
            {"id": opp_id, "title": "Lifecycle Grant"},
        )
        await session.execute(
            text(
                """
                INSERT INTO applications (
                    id, organisation_id, opportunity_id, status
                ) VALUES (:id, :org, :opp, 'approved')
                """
            ),
            {"id": app_id, "org": org_id, "opp": opp_id},
        )
        await session.execute(
            text(
                """
                INSERT INTO approval_tokens (
                    id, token, application_id, organisation_id, action, status,
                    content_digest, expires_at
                ) VALUES (
                    :id, :token, :app, :org, 'send_funder_email', 'consumed',
                    :digest, :exp
                )
                """
            ),
            {
                "id": tok_id,
                "token": f"tok-{tok_id[:8]}",
                "app": app_id,
                "org": org_id,
                "digest": digest,
                "exp": datetime.now(timezone.utc).replace(year=2099),
            },
        )
        await session.execute(
            text(
                """
                INSERT INTO email_outbox (
                    id, organisation_id, application_id, approval_token_id,
                    to_addresses_json, subject, body, content_digest,
                    status, attempts, idempotency_key
                ) VALUES (
                    :id, :org, :app, :tok,
                    :to_json, :subject, :body, :digest,
                    'pending', 0, :idem
                )
                """
            ),
            {
                "id": outbox_id,
                "org": org_id,
                "app": app_id,
                "tok": tok_id,
                "to_json": '["funder@example.org"]',
                "subject": final["subject"],
                "body": final["body"],
                "digest": digest,
                "idem": f"idem-{outbox_id[:12]}",
            },
        )
        await session.commit()

    return {
        "org_id": org_id,
        "outbox_id": outbox_id,
    }


@pytest.mark.asyncio
async def test_sequential_send_across_event_loops(seed_engine, monkeypatch):
    """Ten sequential send_communication calls in one process (new loop each)."""
    clear_dry_run_outbox()
    _configure_worker_env(monkeypatch)

    seeded_rows = []
    for _ in range(10):
        seeded_rows.append(await _seed_approved_outbox(seed_engine))

    for row in seeded_rows:
        result = send_communication(
            {"outbox_id": row["outbox_id"], "organisation_id": row["org_id"]}
        )
        assert result["status"] in ("delivered", "dry_run"), result

    assert len(get_dry_run_outbox()) == 10

    # Second pass: already delivered, no extra SMTP dry-runs
    for row in seeded_rows:
        result = send_communication(
            {"outbox_id": row["outbox_id"], "organisation_id": row["org_id"]}
        )
        assert result["status"] == "already_delivered"

    assert len(get_dry_run_outbox()) == 10

    factory = _factory(seed_engine)
    async with factory() as session:
        for row in seeded_rows:
            status = (
                await session.execute(
                    text("SELECT status FROM email_outbox WHERE id = :id"),
                    {"id": row["outbox_id"]},
                )
            ).scalar()
            assert status == OUTBOX_DELIVERED


@pytest.mark.asyncio
async def test_sequential_recovery_cycles(seed_engine, monkeypatch):
    """Multiple recover_outbox cycles after sends in the same process."""
    clear_dry_run_outbox()
    _configure_worker_env(monkeypatch)

    a = await _seed_approved_outbox(seed_engine)
    b = await _seed_approved_outbox(seed_engine)

    r1 = recover_outbox()
    assert r1["status"] == "ok"
    assert r1["candidates"] >= 2

    before = len(get_dry_run_outbox())
    assert before >= 2

    r2 = recover_outbox()
    assert r2["status"] == "ok"
    # No additional deliveries
    assert len(get_dry_run_outbox()) == before

    r3 = recover_outbox()
    assert r3["status"] == "ok"
    assert len(get_dry_run_outbox()) == before

    factory = _factory(seed_engine)
    async with factory() as session:
        for row in (a, b):
            status = (
                await session.execute(
                    text("SELECT status FROM email_outbox WHERE id = :id"),
                    {"id": row["outbox_id"]},
                )
            ).scalar()
            assert status == OUTBOX_DELIVERED


@pytest.mark.asyncio
async def test_mixed_send_and_recovery_same_process(seed_engine, monkeypatch):
    """Send, then recovery, then more sends — single process, many loops."""
    clear_dry_run_outbox()
    _configure_worker_env(monkeypatch)

    first = await _seed_approved_outbox(seed_engine)
    r = send_communication(
        {"outbox_id": first["outbox_id"], "organisation_id": first["org_id"]}
    )
    assert r["status"] in ("delivered", "dry_run")

    pending = await _seed_approved_outbox(seed_engine)
    out = recover_outbox()
    assert out["status"] == "ok"

    factory = _factory(seed_engine)
    async with factory() as session:
        st = (
            await session.execute(
                text("SELECT status FROM email_outbox WHERE id = :id"),
                {"id": pending["outbox_id"]},
            )
        ).scalar()
        assert st == OUTBOX_DELIVERED

    more = [await _seed_approved_outbox(seed_engine) for _ in range(3)]
    for row in more:
        result = send_communication(
            {"outbox_id": row["outbox_id"], "organisation_id": row["org_id"]}
        )
        assert result["status"] in ("delivered", "dry_run")


@pytest.mark.asyncio
async def test_failed_task_does_not_hang_connections(seed_engine, monkeypatch):
    """Permanent failure then a successful task — no hung connections/transactions."""
    clear_dry_run_outbox()
    _configure_worker_env(monkeypatch)

    bad = await _seed_approved_outbox(seed_engine)
    fail = send_communication(
        {"outbox_id": bad["outbox_id"], "organisation_id": str(uuid.uuid4())}
    )
    assert fail["status"] == OUTBOX_PERMANENT
    assert get_dry_run_outbox() == []

    good = await _seed_approved_outbox(seed_engine)
    ok = send_communication(
        {"outbox_id": good["outbox_id"], "organisation_id": good["org_id"]}
    )
    assert ok["status"] in ("delivered", "dry_run")
    assert len(get_dry_run_outbox()) == 1

    # Cache cleared after dispose
    from app import db as dbmod

    assert dbmod._worker_session_factory is None
    assert dbmod._worker_engine is None


@pytest.mark.asyncio
async def test_worker_engine_disposed_between_tasks(seed_engine, monkeypatch):
    """After each task, distinct worker engine cache is empty (Option B)."""
    clear_dry_run_outbox()
    _configure_worker_env(monkeypatch)
    from app import db as dbmod

    row = await _seed_approved_outbox(seed_engine)
    send_communication(
        {"outbox_id": row["outbox_id"], "organisation_id": row["org_id"]}
    )
    assert dbmod._worker_engine is None
    assert dbmod._worker_session_factory is None

    recover_outbox()
    assert dbmod._worker_engine is None
    assert dbmod._worker_session_factory is None


@pytest.mark.asyncio
async def test_roles_remain_separated_after_lifecycle(seed_engine, monkeypatch):
    """App vs worker DSNs stay distinct; neither is superuser/BYPASSRLS."""
    _configure_worker_env(monkeypatch)
    assert APP_URL != WORKER_URL
    assert "grantpilot_worker" in WORKER_URL
    assert "grantpilot_app" in APP_URL

    eng = create_async_engine(WORKER_URL, echo=False)
    try:
        factory = _factory(eng)
        async with factory() as session:
            is_super = (
                await session.execute(text("SELECT current_setting('is_superuser')"))
            ).scalar()
            assert is_super == "off"
            bypass = (
                await session.execute(
                    text(
                        "SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user"
                    )
                )
            ).scalar()
            assert bypass is False
            who = (await session.execute(text("SELECT current_user"))).scalar()
            assert who == "grantpilot_worker"
    finally:
        await eng.dispose()

    eng_app = create_async_engine(APP_URL, echo=False)
    try:
        factory = _factory(eng_app)
        async with factory() as session:
            who = (await session.execute(text("SELECT current_user"))).scalar()
            assert who == "grantpilot_app"
            is_super = (
                await session.execute(text("SELECT current_setting('is_superuser')"))
            ).scalar()
            assert is_super == "off"
    finally:
        await eng_app.dispose()
