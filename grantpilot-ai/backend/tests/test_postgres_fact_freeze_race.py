"""PostgreSQL concurrency: fact confirmation vs freeze; dual-action approval.

Production confirm path (app.api.documents.confirm_document_fact) locks every
associated application via lock_application (SELECT FOR UPDATE) before mutating
DocumentFact.status. freeze_application_version uses the same lock.

Ordered tests force both serializations with asyncio barriers, follower readiness
immediately before lock_application, and database-level lock-wait observation
via pg_stat_activity / pg_locks (monitor connection).
"""
from __future__ import annotations

import asyncio
import os
import time
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import (
    Application,
    ApplicationVersion,
    ApplicationVersionFact,
    ApprovalToken,
    DocumentFact,
)
from app.services import application_versions as av_mod
from app.services.application_versions import (
    freeze_application_version,
    lock_application,
    verify_version_hash,
)
from app.workflow import issue_approval_token

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
# Owner/migration role in CI can observe other backends' wait state.
MONITOR_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL (PostgreSQL)",
)

BARRIER_TIMEOUT_S = 15.0
NEGATIVE_COMPLETE_S = 8.0
LOCK_POLL_TIMEOUT_S = 5.0
LOCK_POLL_INTERVAL_S = 0.05


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False, pool_size=8)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def monitor_engine():
    """Optional elevated connection for pg_stat_activity / pg_locks observation."""
    if not MONITOR_URL.startswith("postgresql"):
        yield None
        return
    eng = create_async_engine(MONITOR_URL, echo=False, pool_size=2)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _set_org(session: AsyncSession, org_id: str) -> None:
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org, false)"),
        {"org": org_id},
    )


async def _set_application_name(session: AsyncSession, name: str) -> None:
    await session.execute(
        text("SELECT set_config('application_name', :name, true)"),
        {"name": name},
    )


async def _seed(session: AsyncSession, org_id: str) -> tuple[str, str, str]:
    opp_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    doc_id = str(uuid.uuid4())
    fact_id = str(uuid.uuid4())
    await session.execute(
        text("INSERT INTO organisations (id, name) VALUES (:id, :name) ON CONFLICT DO NOTHING"),
        {"id": org_id, "name": "Race Org"},
    )
    await session.execute(
        text(
            "INSERT INTO funding_opportunities "
            "(id, title, opportunity_type, verification_status, status, record_type) "
            "VALUES (:id, 'R', 'grant', 'verified', 'active', 'open_call')"
        ),
        {"id": opp_id},
    )
    await session.execute(
        text(
            "INSERT INTO applications "
            "(id, organisation_id, opportunity_id, status, draft_json) "
            "VALUES (:id, :org, :opp, 'draft', "
            "'{\"title\": \"D\", \"sections\": [], \"mode\": \"deterministic\", "
            "\"generation_meta\": {\"evidence_selection_fingerprint\": \"x\"}}')"
        ),
        {"id": app_id, "org": org_id, "opp": opp_id},
    )
    await session.execute(
        text(
            "INSERT INTO documents "
            "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
            "VALUES (:id, :org, 'e.pdf', 'registration', 10, :sk, :ch)"
        ),
        {"id": doc_id, "org": org_id, "sk": f"{org_id}/e.pdf", "ch": "b" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO application_documents "
            "(id, organisation_id, application_id, document_id, role) "
            "VALUES (:id, :org, :app, :doc, 'registration')"
        ),
        {"id": str(uuid.uuid4()), "org": org_id, "app": app_id, "doc": doc_id},
    )
    await session.execute(
        text(
            "INSERT INTO document_facts "
            "(id, organisation_id, document_id, fact_key, fact_value, status, confidence) "
            "VALUES (:id, :org, :doc, 'reg_number', 'REG-1', 'pending', 0.9)"
        ),
        {"id": fact_id, "org": org_id, "doc": doc_id},
    )
    await session.commit()
    return app_id, doc_id, fact_id


async def _confirm_fact_production_style(
    session: AsyncSession,
    *,
    org_id: str,
    app_id: str,
    fact_id: str,
    hold_before_commit: asyncio.Event | None = None,
    release: asyncio.Event | None = None,
    take_lock: bool = True,
    about_to_lock: asyncio.Event | None = None,
    application_name: str | None = None,
) -> str:
    """Mirror confirm_document_fact locking + status mutation (no HTTP/auth).

    Uses production lock_application when take_lock is True.
    about_to_lock is set immediately before lock_application (follower readiness).
    """
    await _set_org(session, org_id)
    if application_name:
        await _set_application_name(session, application_name)
    if take_lock:
        if about_to_lock is not None:
            about_to_lock.set()
        app = await lock_application(session, app_id, org_id)
        if app.status in ("pending_approval", "approved", "submitted"):
            raise RuntimeError(f"cannot confirm under status {app.status}")
    elif about_to_lock is not None:
        # Negative control: signal readiness at the same program point, no lock.
        about_to_lock.set()
    fact = await session.get(DocumentFact, fact_id)
    assert fact is not None
    fact.status = "confirmed"
    fact.confirmed_at = datetime.now(timezone.utc)
    if hold_before_commit is not None:
        hold_before_commit.set()
        assert release is not None
        await asyncio.wait_for(release.wait(), timeout=BARRIER_TIMEOUT_S)
    await session.commit()
    return "confirmed"


async def _poll_backend_waiting_on_lock(
    monitor_engine,
    application_name: str,
    *,
    timeout_s: float = LOCK_POLL_TIMEOUT_S,
) -> bool:
    """Return True if a backend with application_name is waiting on a lock.

    Uses GRANTPILOT_DATABASE_URL (CI owner role) when available so other
    sessions are visible. Falls back to False if monitor is unavailable.
    """
    if monitor_engine is None:
        return False
    factory = _factory(monitor_engine)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        async with factory() as session:
            # Prefer wait_event_type=Lock; also accept ungranted row locks.
            row = (
                await session.execute(
                    text(
                        """
                        SELECT a.pid
                        FROM pg_stat_activity a
                        WHERE a.application_name = :name
                          AND a.wait_event_type = 'Lock'
                        LIMIT 1
                        """
                    ),
                    {"name": application_name},
                )
            ).first()
            if row:
                return True
            row = (
                await session.execute(
                    text(
                        """
                        SELECT a.pid
                        FROM pg_stat_activity a
                        JOIN pg_locks l ON l.pid = a.pid
                        WHERE a.application_name = :name
                          AND NOT l.granted
                        LIMIT 1
                        """
                    ),
                    {"name": application_name},
                )
            ).first()
            if row:
                return True
        await asyncio.sleep(LOCK_POLL_INTERVAL_S)
    return False


@pytest.mark.asyncio
async def test_confirm_then_freeze_sees_confirmed_fact(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await _set_org(session, org_id)
        app_id, doc_id, fact_id = await _seed(session, org_id)

    async def confirm():
        async with factory() as session:
            return await _confirm_fact_production_style(
                session, org_id=org_id, app_id=app_id, fact_id=fact_id
            )

    async def freeze():
        async with factory() as session:
            await _set_org(session, org_id)
            app = await session.get(Application, app_id)
            version = await freeze_application_version(
                session, application=app, organisation_id=org_id
            )
            await session.commit()
            return version.id

    await confirm()
    version_id = await freeze()

    async with factory() as session:
        await _set_org(session, org_id)
        facts = list(
            (
                await session.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version_id
                    )
                )
            ).scalars().all()
        )
        assert len(facts) == 1
        assert facts[0].document_fact_id == fact_id
        assert facts[0].fact_value == "REG-1"


@pytest.mark.asyncio
async def test_concurrent_confirm_and_freeze_consistent_snapshot(app_engine):
    """True concurrent confirm ∥ freeze: frozen snapshot is consistent with lock order.

    Both paths serialize on the application row (FOR UPDATE).
    Outcomes after both commit:
    - If confirm wins first: frozen version includes the confirmed fact.
    - If freeze wins first: frozen version has zero facts (fact was still pending);
      live document_facts becomes confirmed afterward.
    Never: partial/orphan AVF rows beyond these two serializations.
    """
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await _set_org(session, org_id)
        app_id, doc_id, fact_id = await _seed(session, org_id)

    async def confirm():
        async with factory() as session:
            return await _confirm_fact_production_style(
                session, org_id=org_id, app_id=app_id, fact_id=fact_id
            )

    async def freeze():
        async with factory() as session:
            await _set_org(session, org_id)
            app = await session.get(Application, app_id)
            version = await freeze_application_version(
                session, application=app, organisation_id=org_id
            )
            await session.commit()
            return version.id

    confirm_result, version_id = await asyncio.gather(confirm(), freeze())
    assert confirm_result == "confirmed"
    assert version_id

    async with factory() as session:
        await _set_org(session, org_id)
        live = (
            await session.execute(
                text(
                    "SELECT status FROM document_facts "
                    "WHERE id = :id AND organisation_id = :org"
                ),
                {"id": fact_id, "org": org_id},
            )
        ).scalar_one()
        assert live == "confirmed"

        facts = list(
            (
                await session.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version_id
                    )
                )
            ).scalars().all()
        )
        assert len(facts) in (0, 1), facts
        if len(facts) == 1:
            assert facts[0].document_fact_id == fact_id
            assert facts[0].fact_value == "REG-1"
            assert facts[0].document_id == doc_id


@pytest.mark.asyncio
async def test_ordered_confirm_first_freeze_sees_confirmed_fact(app_engine, monitor_engine):
    """Forced confirm→freeze: freeze_application_version's own lock waits on PG.

    follower_ready is set by a wrapper around the lock_application symbol that
    freeze_application_version resolves in app.services.application_versions.
    The follower does not call lock_application itself. PostgreSQL monitoring
    is still required to prove the follower is waiting on a row lock.
    """
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    follower_name = f"gp_freeze_follower_{uuid.uuid4().hex[:8]}"
    async with factory() as session:
        await _set_org(session, org_id)
        app_id, doc_id, fact_id = await _seed(session, org_id)

    held = asyncio.Event()
    release = asyncio.Event()
    follower_ready = asyncio.Event()
    original_lock = av_mod.lock_application

    async def _instrumented_lock(*args, **kwargs):
        follower_ready.set()
        return await original_lock(*args, **kwargs)

    async def confirm_leader():
        async with factory() as session:
            return await _confirm_fact_production_style(
                session,
                org_id=org_id,
                app_id=app_id,
                fact_id=fact_id,
                hold_before_commit=held,
                release=release,
                take_lock=True,
                application_name="gp_confirm_leader",
            )

    async def freeze_follower():
        await asyncio.wait_for(held.wait(), timeout=BARRIER_TIMEOUT_S)
        # Patch the symbol freeze_application_version calls, not a test-side lock.
        av_mod.lock_application = _instrumented_lock
        try:
            async with factory() as session:
                await _set_org(session, org_id)
                await _set_application_name(session, follower_name)
                app = await session.get(Application, app_id)
                version = await freeze_application_version(
                    session, application=app, organisation_id=org_id
                )
                await session.commit()
                return version
        finally:
            av_mod.lock_application = original_lock

    confirm_task = asyncio.create_task(confirm_leader())
    await asyncio.wait_for(held.wait(), timeout=BARRIER_TIMEOUT_S)
    freeze_task = asyncio.create_task(freeze_follower())

    try:
        await asyncio.wait_for(follower_ready.wait(), timeout=BARRIER_TIMEOUT_S)
    except TimeoutError as exc:
        raise AssertionError(
            "freeze_application_version did not invoke "
            "app.services.application_versions.lock_application "
            f"(instrumented symbol id={id(original_lock)})"
        ) from exc
    saw_lock_wait = await _poll_backend_waiting_on_lock(
        monitor_engine, follower_name, timeout_s=LOCK_POLL_TIMEOUT_S
    )
    assert not freeze_task.done(), (
        "freeze completed while confirm still held the application row lock; "
        "SELECT FOR UPDATE serialization is broken"
    )
    if monitor_engine is not None:
        assert saw_lock_wait, (
            f"follower {follower_name!r} did not appear in pg_stat_activity/pg_locks "
            "as waiting on Lock after freeze service invoked lock_application"
        )

    release.set()
    confirm_result, version = await asyncio.wait_for(
        asyncio.gather(confirm_task, freeze_task),
        timeout=BARRIER_TIMEOUT_S,
    )
    assert confirm_result == "confirmed"

    async with factory() as session:
        await _set_org(session, org_id)
        live = (
            await session.execute(
                text(
                    "SELECT status FROM document_facts WHERE id = :id AND organisation_id = :org"
                ),
                {"id": fact_id, "org": org_id},
            )
        ).scalar_one()
        assert live == "confirmed"

        facts = list(
            (
                await session.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version.id
                    )
                )
            ).scalars().all()
        )
        assert len(facts) == 1
        assert facts[0].document_fact_id == fact_id
        assert facts[0].fact_value == "REG-1"

        check = await verify_version_hash(
            session, version_id=version.id, organisation_id=org_id
        )
        assert check["matches"] is True
        assert version.package_hash == check["stored_package_hash"]

        row = await session.get(ApplicationVersion, version.id)
        assert row is not None
        assert row.package_hash == version.package_hash


@pytest.mark.asyncio
async def test_ordered_freeze_first_version_excludes_pending_fact(app_engine, monitor_engine):
    """Forced freeze→confirm: confirm reaches lock_application and waits on PG lock."""
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    follower_name = f"gp_confirm_follower_{uuid.uuid4().hex[:8]}"
    async with factory() as session:
        await _set_org(session, org_id)
        app_id, doc_id, fact_id = await _seed(session, org_id)

    held = asyncio.Event()
    release = asyncio.Event()
    follower_ready = asyncio.Event()

    async def freeze_leader():
        async with factory() as session:
            await _set_org(session, org_id)
            await _set_application_name(session, "gp_freeze_leader")
            app = await session.get(Application, app_id)
            version = await freeze_application_version(
                session, application=app, organisation_id=org_id
            )
            held.set()
            await asyncio.wait_for(release.wait(), timeout=BARRIER_TIMEOUT_S)
            await session.commit()
            return version

    async def confirm_follower():
        await asyncio.wait_for(held.wait(), timeout=BARRIER_TIMEOUT_S)
        async with factory() as session:
            return await _confirm_fact_production_style(
                session,
                org_id=org_id,
                app_id=app_id,
                fact_id=fact_id,
                take_lock=True,
                about_to_lock=follower_ready,
                application_name=follower_name,
            )

    freeze_task = asyncio.create_task(freeze_leader())
    await asyncio.wait_for(held.wait(), timeout=BARRIER_TIMEOUT_S)
    confirm_task = asyncio.create_task(confirm_follower())

    await asyncio.wait_for(follower_ready.wait(), timeout=BARRIER_TIMEOUT_S)
    saw_lock_wait = await _poll_backend_waiting_on_lock(
        monitor_engine, follower_name, timeout_s=LOCK_POLL_TIMEOUT_S
    )
    assert not confirm_task.done(), (
        "confirm completed while freeze still held the application row lock; "
        "SELECT FOR UPDATE serialization is broken"
    )
    if monitor_engine is not None:
        assert saw_lock_wait, (
            f"follower {follower_name!r} did not appear in pg_stat_activity/pg_locks "
            "as waiting on Lock after readiness signal"
        )

    release.set()
    version, confirm_result = await asyncio.wait_for(
        asyncio.gather(freeze_task, confirm_task),
        timeout=BARRIER_TIMEOUT_S,
    )
    assert confirm_result == "confirmed"

    async with factory() as session:
        await _set_org(session, org_id)
        live = (
            await session.execute(
                text(
                    "SELECT status FROM document_facts WHERE id = :id AND organisation_id = :org"
                ),
                {"id": fact_id, "org": org_id},
            )
        ).scalar_one()
        assert live == "confirmed"

        facts = list(
            (
                await session.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version.id
                    )
                )
            ).scalars().all()
        )
        assert facts == [], "freeze-first snapshot must exclude still-pending fact"

        check = await verify_version_hash(
            session, version_id=version.id, organisation_id=org_id
        )
        assert check["matches"] is True
        frozen_hash = version.package_hash

        row = await session.get(ApplicationVersion, version.id)
        assert row is not None
        assert row.package_hash == frozen_hash
        re_facts = list(
            (
                await session.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version.id
                    )
                )
            ).scalars().all()
        )
        assert re_facts == []


@pytest.mark.asyncio
async def test_negative_control_without_lock_follower_is_not_blocked(
    app_engine, monitor_engine
):
    """Skip confirm-side application lock: freeze is NOT blocked on Lock wait.

    Mirrors positive-test coordination (held + follower readiness) so a missing
    confirm lock would fail the positive wait assertion. Production locking is
    not modified.
    """
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    follower_name = f"gp_neg_freeze_{uuid.uuid4().hex[:8]}"
    async with factory() as session:
        await _set_org(session, org_id)
        app_id, doc_id, fact_id = await _seed(session, org_id)

    held = asyncio.Event()
    release = asyncio.Event()
    follower_ready = asyncio.Event()

    async def confirm_without_lock():
        async with factory() as session:
            return await _confirm_fact_production_style(
                session,
                org_id=org_id,
                app_id=app_id,
                fact_id=fact_id,
                hold_before_commit=held,
                release=release,
                take_lock=False,
                application_name="gp_confirm_no_lock",
            )

    async def freeze_follower():
        await asyncio.wait_for(held.wait(), timeout=BARRIER_TIMEOUT_S)
        async with factory() as session:
            await _set_org(session, org_id)
            await _set_application_name(session, follower_name)
            follower_ready.set()
            # Production freeze path (includes lock_application) — must not block.
            app = await session.get(Application, app_id)
            version = await freeze_application_version(
                session, application=app, organisation_id=org_id
            )
            await session.commit()
            return version.id

    confirm_task = asyncio.create_task(confirm_without_lock())
    await asyncio.wait_for(held.wait(), timeout=BARRIER_TIMEOUT_S)
    freeze_task = asyncio.create_task(freeze_follower())

    await asyncio.wait_for(follower_ready.wait(), timeout=BARRIER_TIMEOUT_S)
    # Positive tests assert saw_lock_wait=True; here the follower must finish
    # without sitting in Lock wait for the poll window.
    saw_lock_wait = await _poll_backend_waiting_on_lock(
        monitor_engine, follower_name, timeout_s=0.4
    )
    version_id = await asyncio.wait_for(freeze_task, timeout=NEGATIVE_COMPLETE_S)
    assert version_id
    if monitor_engine is not None:
        assert not saw_lock_wait, (
            "negative control expected no sustained Lock wait on freeze follower "
            "when confirm omitted application lock"
        )

    release.set()
    await asyncio.wait_for(confirm_task, timeout=BARRIER_TIMEOUT_S)


@pytest.mark.asyncio
async def test_concurrent_different_action_approval_only_one_pending(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await _set_org(session, org_id)
        app_id, doc_id, fact_id = await _seed(session, org_id)
        await session.execute(
            text(
                "UPDATE document_facts SET status = 'confirmed' "
                "WHERE id = :id"
            ),
            {"id": fact_id},
        )
        app = await session.get(Application, app_id)
        version = await freeze_application_version(
            session, application=app, organisation_id=org_id
        )
        await session.commit()
        version_id = version.id
        package_hash = version.package_hash

    async def issue(action: str):
        async with factory() as session:
            await _set_org(session, org_id)
            app = await session.get(Application, app_id)
            try:
                token = await issue_approval_token(
                    session,
                    application=app,
                    action=action,
                    requested_by=None,
                    application_version_id=version_id,
                    package_hash=package_hash,
                )
                await session.commit()
                return ("ok", token.id, action)
            except Exception as exc:  # noqa: BLE001
                await session.rollback()
                return ("err", str(exc), action)

    results = await asyncio.gather(
        issue("external_submit"),
        issue("send_funder_email"),
    )
    oks = [r for r in results if r[0] == "ok"]
    errs = [r for r in results if r[0] == "err"]
    assert len(oks) == 1, results
    assert len(errs) == 1, results

    async with factory() as session:
        await _set_org(session, org_id)
        pending = list(
            (
                await session.execute(
                    select(ApprovalToken).where(
                        ApprovalToken.application_id == app_id,
                        ApprovalToken.application_version_id == version_id,
                        ApprovalToken.status == "pending",
                    )
                )
            ).scalars().all()
        )
        assert len(pending) == 1
        app = await session.get(Application, app_id)
        assert app.status == "pending_approval"
