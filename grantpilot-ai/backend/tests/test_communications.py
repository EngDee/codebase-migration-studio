"""Follow-up email requires approved send_funder_email token.

Founder notification emails (approval request / decision) are intentional and
must not be confused with funder communications in outbox assertions.
"""
import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FundingOpportunity
from app.services.email import clear_dry_run_outbox, get_dry_run_outbox

# Ensure dispatch runs inline in tests
os.environ.setdefault("GRANTPILOT_ENV", "test")


def _messages_to(recipient: str):
    target = recipient.lower()
    return [
        m
        for m in get_dry_run_outbox()
        if any(a.lower() == target for a in (m.to_addresses or []))
    ]


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    clear_dry_run_outbox()
    await init_db()
    async with SessionLocal() as db:
        db.add(
            FundingOpportunity(
                id="opp-mail-1",
                title="Verified Mail Test Grant",
                funder="Test Fund",
                opportunity_type="grant",
                record_type="open_call",
                summary=(
                    "Climate adaptation support in Kenya for early stage organisations. "
                    "Enough summary text for eligibility depth checks during setup."
                ),
                verification_status="verified",
                countries="KE",
                sectors="Climate",
                source_url="https://www.undp.org/kenya/example-mail",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    clear_dry_run_outbox()


async def _setup_approved_app(
    client: AsyncClient,
    token: str,
    action: str,
    *,
    to_email: str | None = None,
    subject: str | None = None,
    body: str | None = None,
) -> str:
    headers = {"Authorization": f"Bearer {token}"}
    await client.put(
        "/api/v1/profile",
        headers=headers,
        json={
            "company_name": "Mail Org",
            "country": "Kenya",
            "sector": "Climate & environment",
            "stage": "Early stage",
            "summary": "Climate work",
        },
    )
    created = await client.post(
        "/api/v1/applications",
        headers=headers,
        json={"opportunity_id": "opp-mail-1"},
    )
    app_id = created.json()["id"]
    await client.post(f"/api/v1/applications/{app_id}/run-eligibility", headers=headers)
    await client.post(f"/api/v1/applications/{app_id}/run-draft", headers=headers)
    payload: dict = {"action": action}
    if action == "send_funder_email":
        payload.update(
            {
                "to_email": to_email or "funder@example.org",
                "subject": subject or "Question about application process",
                "body": body
                or "Hello, we are preparing materials and would like to confirm eligibility documentation.",
            }
        )
    req = await client.post(
        f"/api/v1/applications/{app_id}/request-approval",
        headers=headers,
        json=payload,
    )
    assert req.status_code == 200, req.text
    approval = req.json()["token"]
    decided = await client.post(
        "/api/v1/applications/approvals/decide",
        headers=headers,
        json={"token": approval, "decide": "approved"},
    )
    assert decided.status_code == 200, decided.text
    return app_id


@pytest.mark.asyncio
async def test_follow_up_blocked_without_email_approval():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "mail1@example.com",
                "password": "password123",
                "organisation_name": "Mail Org 1",
            },
        )
        token = reg.json()["access_token"]
        app_id = await _setup_approved_app(client, token, "external_submit")

        assert len(_messages_to("mail1@example.com")) >= 1

        blocked = await client.post(
            "/api/v1/communications/follow-up",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Introduction",
                "body": "We would like to introduce our organisation and ask about the process.",
            },
        )
        assert blocked.status_code == 403
        assert _messages_to("funder@example.org") == []


@pytest.mark.asyncio
async def test_follow_up_sends_after_email_approval():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "mail2@example.com",
                "password": "password123",
                "organisation_name": "Mail Org 2",
            },
        )
        token = reg.json()["access_token"]
        subject = "Question about application process"
        body = "Hello, we are preparing materials and would like to confirm eligibility documentation."
        app_id = await _setup_approved_app(
            client, token, "send_funder_email", subject=subject, body=body
        )

        founder_before = len(_messages_to("mail2@example.com"))
        assert founder_before >= 1

        sent = await client.post(
            "/api/v1/communications/follow-up",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": subject,
                "body": body,
            },
        )
        assert sent.status_code == 200, sent.text
        body_json = sent.json()
        assert body_json["status"] in ("dry_run", "delivered", "queued")
        assert body_json.get("outbox_id")
        assert body_json.get("dispatch") in ("inline", "celery", "deferred_recovery")

        funder_msgs = _messages_to("funder@example.org")
        assert len(funder_msgs) == 1
        assert funder_msgs[0].to_addresses == ["funder@example.org"]
        assert "application process" in funder_msgs[0].subject.lower()

        assert len(_messages_to("mail2@example.com")) == founder_before

        again = await client.post(
            "/api/v1/communications/follow-up",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Second try",
                "body": "Should not send without a new approval token from the founder.",
            },
        )
        assert again.status_code == 403
        assert len(_messages_to("funder@example.org")) == 1
