"""Follow-up email requires approved send_funder_email token bound to a frozen version.

Founder notification emails (approval request / decision) are intentional and
must not be confused with funder communications in outbox assertions.
"""
import io
import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FundingOpportunity
from app.services.email import clear_dry_run_outbox, get_dry_run_outbox
from tests.auth_helpers import csrf_headers, register_session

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


async def _upload_and_associate(
    client: AsyncClient, headers: dict[str, str], app_id: str
) -> str:
    files = {
        "file": ("mail-evidence.pdf", io.BytesIO(b"%PDF-1.4 mail evidence"), "application/pdf")
    }
    up = await client.post(
        "/api/v1/documents",
        headers=headers,
        files=files,
        data={"category": "registration"},
    )
    assert up.status_code == 200, up.text
    doc_id = up.json()["id"]
    assoc = await client.put(
        f"/api/v1/applications/{app_id}/documents",
        headers=headers,
        json={"document_ids": [doc_id]},
    )
    assert assoc.status_code == 200, assoc.text
    return doc_id


async def _freeze_and_bind(
    client: AsyncClient,
    headers: dict[str, str],
    app_id: str,
) -> tuple[str, str]:
    freeze = await client.post(
        f"/api/v1/applications/{app_id}/versions",
        headers=headers,
        json={"freeze_note": "approval package"},
    )
    assert freeze.status_code == 200, freeze.text
    body = freeze.json()
    return body["id"], body["package_hash"]


async def _setup_approved_app(
    client: AsyncClient,
    headers: dict[str, str],
    action: str,
    *,
    to_email: str | None = None,
    subject: str | None = None,
    body: str | None = None,
) -> tuple[str, str, str]:
    """Returns (application_id, version_id, package_hash)."""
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
    await _upload_and_associate(client, headers, app_id)
    await client.post(f"/api/v1/applications/{app_id}/run-eligibility", headers=headers)
    await client.post(f"/api/v1/applications/{app_id}/run-draft", headers=headers)

    version_id, package_hash = await _freeze_and_bind(client, headers, app_id)

    payload: dict = {
        "action": action,
        "application_version_id": version_id,
        "package_hash": package_hash,
    }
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
    return app_id, version_id, package_hash


@pytest.mark.asyncio
async def test_follow_up_blocked_without_email_approval():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(
            client, email="mail1@example.com", organisation_name="Mail Org 1"
        )
        headers = csrf_headers(data["csrf_token"])
        app_id, version_id, package_hash = await _setup_approved_app(
            client, headers, "external_submit"
        )

        assert len(_messages_to("mail1@example.com")) >= 1

        blocked = await client.post(
            "/api/v1/communications/follow-up",
            headers=headers,
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Introduction",
                "body": "We would like to introduce our organisation and ask about the process.",
                "application_version_id": version_id,
                "package_hash": package_hash,
            },
        )
        assert blocked.status_code == 403
        assert _messages_to("funder@example.org") == []


@pytest.mark.asyncio
async def test_follow_up_sends_after_email_approval():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(
            client, email="mail2@example.com", organisation_name="Mail Org 2"
        )
        headers = csrf_headers(data["csrf_token"])
        subject = "Question about application process"
        body = "Hello, we are preparing materials and would like to confirm eligibility documentation."
        app_id, version_id, package_hash = await _setup_approved_app(
            client, headers, "send_funder_email", subject=subject, body=body
        )

        founder_before = len(_messages_to("mail2@example.com"))
        assert founder_before >= 1

        sent = await client.post(
            "/api/v1/communications/follow-up",
            headers=headers,
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": subject,
                "body": body,
                "application_version_id": version_id,
                "package_hash": package_hash,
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
            headers=headers,
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Second try",
                "body": "Should not send without a new approval token from the founder.",
                "application_version_id": version_id,
                "package_hash": package_hash,
            },
        )
        assert again.status_code == 403
        assert len(_messages_to("funder@example.org")) == 1
