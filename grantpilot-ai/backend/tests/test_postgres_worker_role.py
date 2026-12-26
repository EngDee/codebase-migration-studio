"""PostgreSQL worker role — outbox recovery and privilege boundaries.

Requires:
- GRANTPILOT_DATABASE_URL — migration/seed role (may be superuser in CI only for DDL)
- GRANTPILOT_RLS_DATABASE_URL — grantpilot_app (NOSUPERUSER NOBYPASSRLS)
- GRANTPILOT_WORKER_DATABASE_URL — grantpilot_worker (NOSUPERUSER NOBYPASSRLS)

Skipped unless all three point at PostgreSQL.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.services.email import clear_dry_run_outbox, get_dry_run_outbox
from app.services.outbox import (
    OUTBOX_DELIVERED,
    OUTBOX_PERMANENT,
    OUTBOX_RETRYABLE,
    build_final_funder_message,
    list_dispatch_candidates,
    process_outbox_row,
    reclaim_stale_processing,
)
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


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def worker_engine():
    eng = create_async_engine(WORKER_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _set_org(session: AsyncSession, org_id: str) -> None:
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org, false)"),
        {"org": org_id},
    )


def _pg_sqlstate(exc: BaseException) -> str | None:
    """Best-effort PostgreSQL SQLSTATE from driver exception chain."""
    seen: list[BaseException] = [exc]
    orig = getattr(exc, "orig", None)
    if orig is not None and orig is not exc:
        seen.append(orig)
    cause = getattr(exc, "__cause__", None)
    if cause is not None and cause not in seen:
        seen.append(cause)
    for e in seen:
        code = getattr(e, "sqlstate", None) or getattr(e, "pgcode", None)
        if code:
            return str(code)
    return None


async def _seed_approved_outbox(seed_engine, *, org_id: str | None = None) -> dict:
    """Insert org/app/token/outbox via seed connection (bypasses RLS when superuser)."""
    org_id = org_id or str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    tok_id = str(uuid.uuid4())
    opp_id = str(uuid.uuid4())
    outbox_id = str(uuid.uuid4())

    final = build_final_funder_message(
        to_email="funder@example.org",
        subject="Worker role recovery",
        user_body="Please confirm documentation requirements for worker role recovery testing.",
    )
    digest = final["content_digest"]

    factory = _factory(seed_engine)
    async with factory() as session:
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_id, "name": f"Worker Org {org_id[:8]}"},
        )
        await session.execute(
            text(
                """
                INSERT INTO funding_opportunities (
                    id, title, verification_status, record_type, status
                ) VALUES (:id, :title, 'verified', 'open_call', 'active')
                """
            ),
            {"id": opp_id, "title": "Worker Test Grant"},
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
        "app_id": app_id,
        "tok_id": tok_id,
        "outbox_id": outbox_id,
        "digest": digest,
        "final": final,
    }


@pytest.mark.asyncio
async def test_app_and_worker_are_not_superuser(app_engine, worker_engine):
    for eng, label in ((app_engine, "app"), (worker_engine, "worker")):
        factory = _factory(eng)
        async with factory() as session:
            is_super = (
                await session.execute(text("SELECT current_setting('is_superuser')"))
            ).scalar()
            assert is_super == "off", f"{label} role must not be superuser"
            bypass = (
                await session.execute(
                    text(
                        "SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user"
                    )
                )
            ).scalar()
            assert bypass is False, f"{label} role must not have BYPASSRLS"
            user = (await session.execute(text("SELECT current_user"))).scalar()
            if label == "app":
                assert user == "grantpilot_app"
            else:
                assert user == "grantpilot_worker"


@pytest.mark.asyncio
async def test_app_role_outbox_tenant_isolation(seed_engine, app_engine):
    a = await _seed_approved_outbox(seed_engine)
    b = await _seed_approved_outbox(seed_engine)

    factory = _factory(app_engine)
    async with factory() as session:
        await _set_org(session, a["org_id"])
        rows = (await session.execute(text("SELECT id FROM email_outbox"))).fetchall()
        ids = {r[0] for r in rows}
        assert a["outbox_id"] in ids
        assert b["outbox_id"] not in ids

        await session.execute(text("SELECT set_config('app.current_org_id', '', false)"))
        empty = (await session.execute(text("SELECT count(*) FROM email_outbox"))).scalar()
        assert empty == 0


@pytest.mark.asyncio
async def test_worker_lists_pending_across_tenants(seed_engine, worker_engine):
    a = await _seed_approved_outbox(seed_engine)
    b = await _seed_approved_outbox(seed_engine)

    factory = _factory(worker_engine)
    async with factory() as session:
        cands = await list_dispatch_candidates(session)
        ids = {c[0] for c in cands}
        assert a["outbox_id"] in ids
        assert b["outbox_id"] in ids


@pytest.mark.asyncio
async def test_worker_processes_valid_row_once(seed_engine, monkeypatch):
    clear_dry_run_outbox()
    monkeypatch.setenv("GRANTPILOT_WORKER_DATABASE_URL", WORKER_URL)
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    from app.config import get_settings
    from app import db as dbmod

    get_settings.cache_clear()
    dbmod._worker_engine = None
    dbmod._worker_session_factory = None

    seeded = await _seed_approved_outbox(seed_engine)
    r1 = send_communication(
        {"outbox_id": seeded["outbox_id"], "organisation_id": seeded["org_id"]}
    )
    assert r1["status"] in ("delivered", "dry_run")
    assert len(get_dry_run_outbox()) == 1

    r2 = send_communication(
        {"outbox_id": seeded["outbox_id"], "organisation_id": seeded["org_id"]}
    )
    assert r2["status"] == "already_delivered"
    assert len(get_dry_run_outbox()) == 1

    factory = _factory(seed_engine)
    async with factory() as session:
        status = (
            await session.execute(
                text("SELECT status FROM email_outbox WHERE id = :id"),
                {"id": seeded["outbox_id"]},
            )
        ).scalar()
        assert status == OUTBOX_DELIVERED


@pytest.mark.asyncio
async def test_recovery_after_commit_without_dispatch_postgres(seed_engine, monkeypatch):
    """API committed pending row; recovery worker delivers via worker role."""
    clear_dry_run_outbox()
    monkeypatch.setenv("GRANTPILOT_WORKER_DATABASE_URL", WORKER_URL)
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    from app.config import get_settings
    from app import db as dbmod

    get_settings.cache_clear()
    dbmod._worker_engine = None
    dbmod._worker_session_factory = None

    seeded = await _seed_approved_outbox(seed_engine)
    out = recover_outbox()
    assert out["status"] == "ok"
    assert out["candidates"] >= 1
    assert len(get_dry_run_outbox()) >= 1

    factory = _factory(seed_engine)
    async with factory() as session:
        status = (
            await session.execute(
                text("SELECT status FROM email_outbox WHERE id = :id"),
                {"id": seeded["outbox_id"]},
            )
        ).scalar()
        assert status == OUTBOX_DELIVERED

    before = len(get_dry_run_outbox())
    recover_outbox()
    assert len(get_dry_run_outbox()) == before


@pytest.mark.asyncio
async def test_worker_rejects_wrong_org_payload(seed_engine, monkeypatch):
    clear_dry_run_outbox()
    monkeypatch.setenv("GRANTPILOT_WORKER_DATABASE_URL", WORKER_URL)
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    from app.config import get_settings
    from app import db as dbmod

    get_settings.cache_clear()
    dbmod._worker_engine = None
    dbmod._worker_session_factory = None

    seeded = await _seed_approved_outbox(seed_engine)
    result = send_communication(
        {"outbox_id": seeded["outbox_id"], "organisation_id": str(uuid.uuid4())}
    )
    assert result["status"] == OUTBOX_PERMANENT
    assert get_dry_run_outbox() == []


@pytest.mark.asyncio
async def test_worker_cannot_bypass_missing_approval(seed_engine, worker_engine):
    clear_dry_run_outbox()
    outbox_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())
    factory = _factory(seed_engine)
    async with factory() as session:
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_id, "name": "No Token Org"},
        )
        await session.execute(
            text(
                """
                INSERT INTO email_outbox (
                    id, organisation_id, application_id, approval_token_id,
                    to_addresses_json, subject, body, content_digest,
                    status, attempts, idempotency_key
                ) VALUES (
                    :id, :org, NULL, NULL,
                    '["x@example.com"]', 'No token', 'body without approval token xx',
                    :digest, 'pending', 0, :idem
                )
                """
            ),
            {
                "id": outbox_id,
                "org": org_id,
                "digest": "a" * 64,
                "idem": f"idem-notoken-{outbox_id[:8]}",
            },
        )
        await session.commit()

    wfactory = _factory(worker_engine)
    async with wfactory() as session:
        result = await process_outbox_row(
            session, outbox_id, expected_organisation_id=org_id
        )
        await session.commit()
    assert result["status"] == OUTBOX_PERMANENT
    assert get_dry_run_outbox() == []


@pytest.mark.asyncio
async def test_worker_rejects_expired_approval_token(seed_engine, worker_engine):
    """Consumed token past expires_at must not authorize dispatch."""
    clear_dry_run_outbox()
    seeded = await _seed_approved_outbox(seed_engine)
    factory = _factory(seed_engine)
    async with factory() as session:
        await session.execute(
            text("UPDATE approval_tokens SET expires_at = :exp WHERE id = :id"),
            {
                "id": seeded["tok_id"],
                "exp": datetime.now(timezone.utc) - timedelta(days=1),
            },
        )
        await session.commit()

    wfactory = _factory(worker_engine)
    async with wfactory() as session:
        result = await process_outbox_row(
            session, seeded["outbox_id"], expected_organisation_id=seeded["org_id"]
        )
        await session.commit()
    assert result["status"] == OUTBOX_PERMANENT
    assert result.get("detail") == "approval_token_expired"
    assert get_dry_run_outbox() == []


@pytest.mark.asyncio
async def test_worker_rejects_revoked_approval_token(seed_engine, worker_engine):
    clear_dry_run_outbox()
    seeded = await _seed_approved_outbox(seed_engine)
    factory = _factory(seed_engine)
    async with factory() as session:
        await session.execute(
            text("UPDATE approval_tokens SET status = 'revoked' WHERE id = :id"),
            {"id": seeded["tok_id"]},
        )
        await session.commit()

    wfactory = _factory(worker_engine)
    async with wfactory() as session:
        result = await process_outbox_row(
            session, seeded["outbox_id"], expected_organisation_id=seeded["org_id"]
        )
        await session.commit()
    assert result["status"] == OUTBOX_PERMANENT
    assert get_dry_run_outbox() == []


@pytest.mark.asyncio
async def test_worker_rejects_mismatched_token_application(seed_engine, worker_engine):
    """Cross-org approval_token on outbox is rejected by composite FK (R4).

    fk_email_outbox_token_org requires (approval_token_id, organisation_id)
    to match approval_tokens. Attaching another tenant's token must fail at
    the database — not reach application-layer permanent failure.
    """
    clear_dry_run_outbox()
    a = await _seed_approved_outbox(seed_engine)
    b = await _seed_approved_outbox(seed_engine)
    factory = _factory(seed_engine)
    async with factory() as session:
        with pytest.raises((IntegrityError, DBAPIError)) as ei:
            await session.execute(
                text(
                    "UPDATE email_outbox SET approval_token_id = :tok WHERE id = :id"
                ),
                {"id": a["outbox_id"], "tok": b["tok_id"]},
            )
            await session.commit()

        sqlstate = _pg_sqlstate(ei.value)
        msg = f"{ei.value!s} {getattr(ei.value, 'orig', '')!s}".lower()
        assert sqlstate == "23503" or "foreign key" in msg or "fk_email_outbox_token_org" in msg, (
            f"expected FK violation, got sqlstate={sqlstate!r} exc={ei.value!r}"
        )
        await session.rollback()

        # Original valid association must remain intact after failed UPDATE
        row = (
            await session.execute(
                text(
                    "SELECT approval_token_id, organisation_id, status "
                    "FROM email_outbox WHERE id = :id"
                ),
                {"id": a["outbox_id"]},
            )
        ).one()
        assert row[0] == a["tok_id"]
        assert row[1] == a["org_id"]
        assert row[2] == "pending"

    # Worker still processes a correctly associated approval token
    wfactory = _factory(worker_engine)
    async with wfactory() as session:
        result = await process_outbox_row(
            session, a["outbox_id"], expected_organisation_id=a["org_id"]
        )
        await session.commit()
    assert result["status"] in (OUTBOX_DELIVERED, "delivered", "dry_run")
    assert len(get_dry_run_outbox()) >= 1


@pytest.mark.asyncio
async def test_worker_cannot_write_unrelated_tenant_tables(worker_engine):
    factory = _factory(worker_engine)
    async with factory() as session:
        with pytest.raises((ProgrammingError, DBAPIError, Exception)) as ei:
            await session.execute(
                text(
                    "INSERT INTO startup_profiles (id, organisation_id, company_name) "
                    "VALUES (:id, :org, 'Hack')"
                ),
                {"id": str(uuid.uuid4()), "org": str(uuid.uuid4())},
            )
            await session.commit()
        assert ei.value is not None
        await session.rollback()


@pytest.mark.asyncio
async def test_stale_processing_reclaim_on_postgres(seed_engine, worker_engine):
    seeded = await _seed_approved_outbox(seed_engine)
    factory = _factory(seed_engine)
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE email_outbox SET status = 'processing', updated_at = :ts "
                "WHERE id = :id"
            ),
            {
                "id": seeded["outbox_id"],
                "ts": datetime.now(timezone.utc) - timedelta(hours=2),
            },
        )
        await session.commit()

    wfactory = _factory(worker_engine)
    async with wfactory() as session:
        n = await reclaim_stale_processing(session)
        await session.commit()
        assert n >= 1
        status = (
            await session.execute(
                text("SELECT status FROM email_outbox WHERE id = :id"),
                {"id": seeded["outbox_id"]},
            )
        ).scalar()
        assert status == OUTBOX_RETRYABLE


@pytest.mark.asyncio
async def test_production_requires_worker_url(monkeypatch):
    from app.config import Settings

    with pytest.raises(ValueError, match="WORKER_DATABASE_URL"):
        Settings(
            GRANTPILOT_ENV="production",
            GRANTPILOT_JWT_SECRET="x" * 40,
            GRANTPILOT_SETTINGS_ENCRYPTION_KEY="y" * 40,
            GRANTPILOT_DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
            GRANTPILOT_WORKER_DATABASE_URL=None,
        )
