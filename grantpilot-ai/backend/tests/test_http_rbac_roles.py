"""HTTP-level organisation role matrix tests (S2A-FI-05)."""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import Membership, User
from app.security import hash_password
from tests.auth_helpers import csrf_headers, login_session, register_session

TRUSTED_ORIGIN = "http://localhost:5173"


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _register_founder(client: AsyncClient, email: str, org: str) -> dict:
    return await register_session(client, email=email, organisation_name=org)


async def _add_member(
    *,
    email: str,
    organisation_id: str,
    role: str,
    password: str = "password123",
) -> None:
    async with SessionLocal() as db:
        user = User(
            email=email,
            password_hash=hash_password(password),
            full_name=role,
        )
        db.add(user)
        await db.flush()
        db.add(
            Membership(
                user_id=user.id,
                organisation_id=organisation_id,
                role=role,
                status="active",
            )
        )
        await db.commit()


@pytest.mark.asyncio
async def test_viewer_cannot_upload_document():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        founder = await _register_founder(client, "founder-rbac@example.com", "RBAC Org")
        org_id = founder["organisation_id"]
        await _add_member(
            email="viewer-rbac@example.com",
            organisation_id=org_id,
            role="viewer",
        )
        # Clear founder session; login as viewer
        await client.cookies.clear()
        viewer = await login_session(
            client, email="viewer-rbac@example.com", organisation_id=org_id
        )
        headers = csrf_headers(viewer["csrf_token"])
        res = await client.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": ("t.txt", b"hello", "text/plain")},
            data={"category": "other"},
        )
        assert res.status_code == 403, res.text
        assert "viewer" in res.json()["detail"].lower() or "not permitted" in res.json()["detail"].lower()


@pytest.mark.asyncio
async def test_member_cannot_decide_approval_or_external_submit():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        founder = await _register_founder(client, "founder2@example.com", "RBAC Org 2")
        org_id = founder["organisation_id"]
        await _add_member(
            email="member-rbac@example.com",
            organisation_id=org_id,
            role="member",
        )
        await client.cookies.clear()
        member = await login_session(
            client, email="member-rbac@example.com", organisation_id=org_id
        )
        headers = csrf_headers(member["csrf_token"])

        decide = await client.post(
            "/api/v1/applications/approvals/decide",
            headers=headers,
            json={"token": "not-a-real-token", "decide": "approved"},
        )
        assert decide.status_code == 403, decide.text

        submit = await client.post(
            "/api/v1/applications/00000000-0000-0000-0000-000000000001/external-submit",
            headers=headers,
            json={
                "application_version_id": "00000000-0000-0000-0000-000000000002",
                "package_hash": "a" * 64,
            },
        )
        assert submit.status_code == 403, submit.text


@pytest.mark.asyncio
async def test_viewer_cannot_freeze_version():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        founder = await _register_founder(client, "founder3@example.com", "RBAC Org 3")
        org_id = founder["organisation_id"]
        await _add_member(
            email="viewer2@example.com",
            organisation_id=org_id,
            role="viewer",
        )
        await client.cookies.clear()
        viewer = await login_session(
            client, email="viewer2@example.com", organisation_id=org_id
        )
        headers = csrf_headers(viewer["csrf_token"])
        res = await client.post(
            "/api/v1/applications/00000000-0000-0000-0000-000000000001/versions",
            headers=headers,
            json={},
        )
        assert res.status_code == 403, res.text
