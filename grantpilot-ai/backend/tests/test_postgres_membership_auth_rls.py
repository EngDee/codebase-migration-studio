"""P0-02: membership RLS (0036) + HTTP auth lifecycle under grantpilot_app.

SQL tests use GRANTPILOT_RLS_DATABASE_URL (NOSUPERUSER / NOBYPASSRLS).
HTTP tests override FastAPI get_db so routes and session helpers run against
the restricted app role — not SQLite and not the migration superuser.
"""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from tests.auth_helpers import TRUSTED_ORIGIN, csrf_headers, login_session, register_session

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql") and SUPER_URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_{DATABASE,RLS}_DATABASE_URL on PostgreSQL",
)


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _set_org(session: AsyncSession, org_id: str) -> None:
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org, true)"),
        {"org": org_id},
    )


async def _set_user(session: AsyncSession, user_id: str) -> None:
    await session.execute(
        text("SELECT set_config('app.current_user_id', :uid, true)"),
        {"uid": user_id},
    )


async def _clear_gucs(session: AsyncSession) -> None:
    await session.execute(text("SELECT set_config('app.current_org_id', '', true)"))
    await session.execute(text("SELECT set_config('app.current_user_id', '', true)"))


def _pg_sqlstate(exc: BaseException) -> str | None:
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


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def super_engine():
    eng = create_async_engine(SUPER_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest.mark.asyncio
async def test_app_role_is_grantpilot_app(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        user = (await session.execute(text("SELECT current_user"))).scalar()
        assert user == "grantpilot_app"
        is_super = (await session.execute(text("SELECT current_setting('is_superuser')"))).scalar()
        assert is_super == "off"
        bypass = (
            await session.execute(
                text("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
        ).scalar()
        assert bypass is False


@pytest.mark.asyncio
async def test_membership_select_by_user_guc_across_orgs(super_engine, app_engine):
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    user_a, user_b = str(uuid.uuid4()), str(uuid.uuid4())
    mem_a1, mem_a2, mem_b = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())

    super_f = _factory(super_engine)
    async with super_f() as session:
        for oid, name in ((org_a, "Mem Org A"), (org_b, "Mem Org B")):
            await session.execute(
                text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
                {"id": oid, "name": name},
            )
        for uid, email in ((user_a, f"a-{user_a[:8]}@ex.com"), (user_b, f"b-{user_b[:8]}@ex.com")):
            await session.execute(
                text(
                    "INSERT INTO users (id, email, password_hash, is_active) "
                    "VALUES (:id, :email, 'x', true)"
                ),
                {"id": uid, "email": email},
            )
        await session.execute(
            text(
                "INSERT INTO memberships (id, user_id, organisation_id, role, status) "
                "VALUES (:id, :uid, :org, 'founder', 'active')"
            ),
            {"id": mem_a1, "uid": user_a, "org": org_a},
        )
        await session.execute(
            text(
                "INSERT INTO memberships (id, user_id, organisation_id, role, status) "
                "VALUES (:id, :uid, :org, 'member', 'active')"
            ),
            {"id": mem_a2, "uid": user_a, "org": org_b},
        )
        await session.execute(
            text(
                "INSERT INTO memberships (id, user_id, organisation_id, role, status) "
                "VALUES (:id, :uid, :org, 'founder', 'active')"
            ),
            {"id": mem_b, "uid": user_b, "org": org_b},
        )
        await session.commit()

    app_f = _factory(app_engine)
    async with app_f() as session:
        await _clear_gucs(session)
        await _set_user(session, user_a)
        rows = (
            await session.execute(
                text(
                    "SELECT id FROM memberships WHERE id IN (:a1, :a2, :b) ORDER BY id"
                ),
                {"a1": mem_a1, "a2": mem_a2, "b": mem_b},
            )
        ).fetchall()
        ids = {r[0] for r in rows}
        assert ids == {mem_a1, mem_a2}
        assert mem_b not in ids

        await _clear_gucs(session)
        rows_none = (
            await session.execute(
                text("SELECT id FROM memberships WHERE id IN (:a1, :a2, :b)"),
                {"a1": mem_a1, "a2": mem_a2, "b": mem_b},
            )
        ).fetchall()
        assert rows_none == []

        await _set_org(session, org_a)
        rows_org = (
            await session.execute(
                text("SELECT id FROM memberships WHERE id IN (:a1, :a2, :b)"),
                {"a1": mem_a1, "a2": mem_a2, "b": mem_b},
            )
        ).fetchall()
        assert {r[0] for r in rows_org} == {mem_a1}


@pytest.mark.asyncio
async def test_membership_write_requires_org_guc(super_engine, app_engine):
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    user_id = str(uuid.uuid4())

    super_f = _factory(super_engine)
    async with super_f() as session:
        for oid, name in ((org_a, "W Org A"), (org_b, "W Org B")):
            await session.execute(
                text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
                {"id": oid, "name": name},
            )
        await session.execute(
            text(
                "INSERT INTO users (id, email, password_hash, is_active) "
                "VALUES (:id, :email, 'x', true)"
            ),
            {"id": user_id, "email": f"w-{user_id[:8]}@ex.com"},
        )
        await session.commit()

    app_f = _factory(app_engine)
    async with app_f() as session:
        await _clear_gucs(session)
        await _set_user(session, user_id)
        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO memberships (id, user_id, organisation_id, role, status) "
                    "VALUES (:id, :uid, :org, 'founder', 'active')"
                ),
                {"id": str(uuid.uuid4()), "uid": user_id, "org": org_a},
            )
            await session.commit()
        await session.rollback()

        await _set_org(session, org_a)
        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO memberships (id, user_id, organisation_id, role, status) "
                    "VALUES (:id, :uid, :org, 'founder', 'active')"
                ),
                {"id": str(uuid.uuid4()), "uid": user_id, "org": org_b},
            )
            await session.commit()
        await session.rollback()

        mid = str(uuid.uuid4())
        await session.execute(
            text(
                "INSERT INTO memberships (id, user_id, organisation_id, role, status) "
                "VALUES (:id, :uid, :org, 'founder', 'active')"
            ),
            {"id": mid, "uid": user_id, "org": org_a},
        )
        await session.commit()

        found = (
            await session.execute(
                text("SELECT id FROM memberships WHERE id = :id"), {"id": mid}
            )
        ).scalar()
        assert found == mid


@pytest.mark.asyncio
async def test_http_auth_lifecycle_under_app_role(super_engine, app_engine):
    """register → me → login → me → switch-organisation under grantpilot_app sessions."""
    from app.db import get_db
    from app.main import app

    session_factory = _factory(app_engine)

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        transport = ASGITransport(app=app, lifespan="off")
        email = f"life-{uuid.uuid4().hex[:10]}@example.com"
        password = "password123"

        async with AsyncClient(transport=transport, base_url="http://test") as client:
            reg = await register_session(
                client, email=email, password=password, organisation_name="Life Org A"
            )
            org_a = reg["organisation_id"]
            user_id = reg["user_id"]
            assert reg["role"] == "founder"

            me = await client.get("/api/v1/auth/me")
            assert me.status_code == 200, me.text
            assert me.json()["organisation_id"] == org_a
            assert me.json()["user_id"] == user_id

        # Second client: login without prior cookies
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            logged = await login_session(client, email=email, password=password)
            assert logged["organisation_id"] == org_a
            me2 = await client.get("/api/v1/auth/me")
            assert me2.status_code == 200, me2.text
            assert me2.json()["organisation_id"] == org_a

            # Seed second active membership via superuser (bypass RLS)
            org_b = str(uuid.uuid4())
            super_f = _factory(super_engine)
            async with super_f() as session:
                await session.execute(
                    text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
                    {"id": org_b, "name": "Life Org B"},
                )
                await session.execute(
                    text(
                        "INSERT INTO memberships (id, user_id, organisation_id, role, status) "
                        "VALUES (:id, :uid, :org, 'member', 'active')"
                    ),
                    {"id": str(uuid.uuid4()), "uid": user_id, "org": org_b},
                )
                # Inactive membership for negative switch
                org_c = str(uuid.uuid4())
                await session.execute(
                    text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
                    {"id": org_c, "name": "Life Org C inactive"},
                )
                await session.execute(
                    text(
                        "INSERT INTO memberships (id, user_id, organisation_id, role, status) "
                        "VALUES (:id, :uid, :org, 'member', 'inactive')"
                    ),
                    {"id": str(uuid.uuid4()), "uid": user_id, "org": org_c},
                )
                await session.commit()

            denied = await client.post(
                "/api/v1/auth/switch-organisation",
                json={"organisation_id": org_c},
                headers=csrf_headers(logged["csrf_token"]),
            )
            assert denied.status_code == 403, denied.text

            switched = await client.post(
                "/api/v1/auth/switch-organisation",
                json={"organisation_id": org_b},
                headers=csrf_headers(logged["csrf_token"]),
            )
            assert switched.status_code == 200, switched.text
            body = switched.json()
            assert body["organisation_id"] == org_b
            assert body["role"] == "member"
            assert body.get("csrf_token")

            me3 = await client.get("/api/v1/auth/me")
            assert me3.status_code == 200, me3.text
            assert me3.json()["organisation_id"] == org_b

            # Revoke active membership for current org → session invalid
            async with super_f() as session:
                await session.execute(
                    text(
                        "UPDATE memberships SET status = 'revoked' "
                        "WHERE user_id = :uid AND organisation_id = :org"
                    ),
                    {"uid": user_id, "org": org_b},
                )
                await session.commit()

            me4 = await client.get("/api/v1/auth/me")
            assert me4.status_code == 401, me4.text
    finally:
        app.dependency_overrides.pop(get_db, None)
