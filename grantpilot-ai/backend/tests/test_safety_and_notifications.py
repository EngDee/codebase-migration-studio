"""Safety invariants + founder notification + worker gates."""
import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FundingOpportunity
from app.services.email import clear_dry_run_outbox, get_dry_run_outbox
from app.services.safety import (
    assert_not_automated_portal_action,
    scheduled_discovery_must_use_fixtures,
)
from app.workers import forbidden_portal_submit, send_communication

os.environ.setdefault("GRANTPILOT_ENV", "test")


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    clear_dry_run_outbox()
    async with SessionLocal() as db:
        db.add(
            FundingOpportunity(
                id="opp-safety-1",
                title="Verified Safety Grant",
                funder="Test Agency",
                opportunity_type="grant",
                record_type="open_call",
                summary=(
                    "Climate projects in Kenya for early stage teams with enough summary depth "
                    "for eligibility and draft quality tests to pass."
                ),
                verification_status="verified",
                countries="KE",
                sectors="Climate",
                source_url="https://www.undp.org/kenya/example-safety",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    clear_dry_run_outbox()


async def _client() -> tuple[AsyncClient, str]:
    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "founder-safety@example.com",
            "password": "password123",
            "organisation_name": "Safety Org",
        },
    )
    assert reg.status_code == 200, reg.text
    token = reg.json()["access_token"]
    await client.put(
        "/api/v1/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "company_name": "Safety Org Ltd",
            "country": "Kenya",
            "sector": "Climate & environment",
            "stage": "Early stage",
            "summary": "Climate adaptation cooperative.",
        },
    )
    return client, token


def test_portal_actions_forbidden():
    with pytest.raises(PermissionError):
        assert_not_automated_portal_action("portal_submit")
    with pytest.raises(PermissionError):
        assert_not_automated_portal_action("auto_submit_application")


def test_worker_rejects_unapproved_communication():
    out = send_communication({"to_addresses": ["a@b.com"], "subject": "Hi", "body": "Hello world"})
    assert out["status"] == "rejected"


def test_worker_rejects_portal_submit_task():
    out = forbidden_portal_submit({"application_id": "x"})
    assert out["status"] == "rejected"
    assert "forbidden" in out["detail"].lower() or "portal" in out["detail"].lower()


def test_scheduled_discovery_defaults_to_fixtures(monkeypatch):
    monkeypatch.delenv("GRANTPILOT_DISCOVERY_LIVE", raising=False)
    assert scheduled_discovery_must_use_fixtures() is True


@pytest.mark.asyncio
async def test_request_approval_notifies_founder():
    client, token = await _client()
    headers = {"Authorization": f"Bearer {token}"}
    try:
        created = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-safety-1"},
        )
        app_id = created.json()["id"]
        await client.post(f"/api/v1/applications/{app_id}/run-eligibility", headers=headers)
        await client.post(f"/api/v1/applications/{app_id}/run-draft", headers=headers)
        req = await client.post(
            f"/api/v1/applications/{app_id}/request-approval",
            headers=headers,
            json={"action": "external_submit"},
        )
        assert req.status_code == 200, req.text
        body = req.json()
        assert body["founder_notification"]["status"] in ("dry_run", "sent")
        outbox = get_dry_run_outbox()
        assert any("approval requested" in m.subject.lower() for m in outbox)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_follow_up_requires_approval_token():
    client, token = await _client()
    headers = {"Authorization": f"Bearer {token}"}
    try:
        created = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-safety-1"},
        )
        app_id = created.json()["id"]
        blocked = await client.post(
            "/api/v1/communications/follow-up",
            headers=headers,
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Follow up on our application",
                "body": "We wanted to share additional context about our cooperative.",
            },
        )
        assert blocked.status_code in (403, 400)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_follow_up_after_approved_token():
    client, token = await _client()
    headers = {"Authorization": f"Bearer {token}"}
    try:
        created = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-safety-1"},
        )
        app_id = created.json()["id"]
        await client.post(f"/api/v1/applications/{app_id}/run-eligibility", headers=headers)
        await client.post(f"/api/v1/applications/{app_id}/run-draft", headers=headers)
        subject = "Follow up on our application"
        body = "We wanted to share additional context about our cooperative."
        req = await client.post(
            f"/api/v1/applications/{app_id}/request-approval",
            headers=headers,
            json={
                "action": "send_funder_email",
                "to_email": "funder@example.org",
                "subject": subject,
                "body": body,
            },
        )
        assert req.status_code == 200, req.text
        assert req.json().get("message_preview")
        assert "Sent via GrantPilot" in (req.json()["message_preview"].get("body") or "")
        approval = req.json()["token"]
        await client.post(
            "/api/v1/applications/approvals/decide",
            headers=headers,
            json={"token": approval, "decide": "approved"},
        )
        sent = await client.post(
            "/api/v1/communications/follow-up",
            headers=headers,
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": subject,
                "body": body,
            },
        )
        assert sent.status_code == 200, sent.text
        data = sent.json()
        assert data["approval_token_status"] == "consumed"
        assert data["status"] in ("dry_run", "delivered", "sent", "queued")
        assert data.get("outbox_id")
    finally:
        await client.aclose()
