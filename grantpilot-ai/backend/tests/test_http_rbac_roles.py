"""HTTP-level organisation role matrix tests (S2A-FI-05).

Uses real memberships (founder / member / viewer) and distinct sessions.
Cookie jar is cleared synchronously before switching identities.
"""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.middleware.rbac_gate import match_operation
from app.models import Membership, User
from app.security import hash_password
from tests.auth_helpers import csrf_headers, login_session, register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _register_founder(client: AsyncClient, email: str, org: str) -> dict:
    data = await register_session(client, email=email, organisation_name=org)
    assert data.get("organisation_id")
    assert data.get("csrf_token")
    assert data.get("role") == "founder"
    return data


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


def _switch_session(client: AsyncClient) -> None:
    """Drop prior session cookies (httpx Cookies.clear is synchronous)."""
    client.cookies.clear()


async def _login_as(
    client: AsyncClient,
    *,
    email: str,
    organisation_id: str,
    expected_role: str,
) -> dict:
    _switch_session(client)
    data = await login_session(client, email=email, organisation_id=organisation_id)
    assert data.get("csrf_token"), data
    assert data.get("organisation_id") == organisation_id, data
    assert data.get("role") == expected_role, data
    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    body = me.json()
    assert body["organisation_id"] == organisation_id
    assert body["role"] == expected_role
    return data


def test_match_operation_exact_paths():
    assert match_operation("PUT", "/api/v1/applications/abc/documents") == "evidence_associate"
    assert match_operation("POST", "/api/v1/applications/abc/versions") == "application_freeze"
    assert match_operation("POST", "/api/v1/applications/abc/request-approval") == "approval_request"
    assert match_operation("POST", "/api/v1/applications/approvals/decide") == "approval_decide"
    assert match_operation("POST", "/api/v1/applications/abc/external-submit") == "external_submit_record"
    assert match_operation("POST", "/api/v1/documents") == "document_upload"
    assert match_operation("POST", "/api/v1/documents/facts/f1/confirm") == "evidence_confirm"
    assert match_operation("POST", "/api/v1/applications/abc/run-draft") == "draft_edit"
    assert match_operation("PUT", "/api/v1/applications/abc/draft") == "draft_edit"
    # Unmatched / malformed — no elevated permission mapping
    assert match_operation("GET", "/api/v1/applications") is None
    assert match_operation("POST", "/api/v1/applications/abc/versions/extra") is None
    assert match_operation("PUT", "/api/v1/applications//documents") is None
    assert match_operation("POST", "/api/v1/applications/approvals/decide/extra") is None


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
        viewer = await _login_as(
            client,
            email="viewer-rbac@example.com",
            organisation_id=org_id,
            expected_role="viewer",
        )
        headers = csrf_headers(viewer["csrf_token"])
        res = await client.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": ("t.txt", b"hello", "text/plain")},
            data={"category": "other"},
        )
        assert res.status_code == 403, res.text
        detail = res.json()["detail"].lower()
        assert "viewer" in detail or "not permitted" in detail


@pytest.mark.asyncio
async def test_viewer_cannot_freeze_or_associate_evidence():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        founder = await _register_founder(client, "founder3@example.com", "RBAC Org 3")
        org_id = founder["organisation_id"]
        await _add_member(
            email="viewer2@example.com",
            organisation_id=org_id,
            role="viewer",
        )
        viewer = await _login_as(
            client,
            email="viewer2@example.com",
            organisation_id=org_id,
            expected_role="viewer",
        )
        headers = csrf_headers(viewer["csrf_token"])
        freeze = await client.post(
            "/api/v1/applications/00000000-0000-0000-0000-000000000001/versions",
            headers=headers,
            json={},
        )
        assert freeze.status_code == 403, freeze.text

        associate = await client.put(
            "/api/v1/applications/00000000-0000-0000-0000-000000000001/documents",
            headers=headers,
            json={"document_ids": []},
        )
        assert associate.status_code == 403, associate.text

        request_appr = await client.post(
            "/api/v1/applications/00000000-0000-0000-0000-000000000001/request-approval",
            headers=headers,
            json={
                "application_version_id": "00000000-0000-0000-0000-000000000002",
                "package_hash": "a" * 64,
            },
        )
        assert request_appr.status_code == 403, request_appr.text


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
        member = await _login_as(
            client,
            email="member-rbac@example.com",
            organisation_id=org_id,
            expected_role="member",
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
async def test_founder_can_upload_document():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        founder = await _register_founder(client, "founder-ok@example.com", "RBAC Founder Org")
        headers = csrf_headers(founder["csrf_token"])
        res = await client.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": ("ok.txt", b"founder-upload", "text/plain")},
            data={"category": "other"},
        )
        assert res.status_code in (200, 201), res.text
        assert res.json().get("id")
