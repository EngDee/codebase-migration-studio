"""Approval gate: external submit blocked without founder-approved version-bound token."""
import io

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FundingOpportunity
from tests.auth_helpers import csrf_headers, register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    async with SessionLocal() as db:
        db.add(
            FundingOpportunity(
                id="opp-approve-1",
                title="Verified Approval Test Grant",
                funder="Test Agency",
                opportunity_type="grant",
                record_type="open_call",
                summary=(
                    "This opportunity supports climate projects in Kenya for early stage teams. "
                    "Extra text ensures eligibility source depth for tests."
                ),
                verification_status="verified",
                countries="KE",
                sectors="Climate",
                source_url="https://www.undp.org/kenya/example-call",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _auth_client() -> tuple[AsyncClient, dict[str, str]]:
    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")
    data = await register_session(
        client, email="approver@example.com", organisation_name="Approve Org"
    )
    headers = csrf_headers(data["csrf_token"])
    await client.put(
        "/api/v1/profile",
        headers=headers,
        json={
            "company_name": "Approve Org Ltd",
            "country": "Kenya",
            "sector": "Climate & environment",
            "stage": "Early stage",
            "summary": "Climate adaptation cooperative.",
        },
    )
    return client, headers


async def _upload_and_associate(client: AsyncClient, headers: dict, app_id: str) -> str:
    """Upload one evidence document and associate it with the application."""
    files = {"file": ("evidence.pdf", io.BytesIO(b"%PDF-1.4 evidence bytes"), "application/pdf")}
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
    assert len(assoc.json()) == 1
    return doc_id


@pytest.mark.asyncio
async def test_external_submit_blocked_without_approval():
    client, headers = await _auth_client()
    try:
        created = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-approve-1"},
        )
        assert created.status_code == 200, created.text
        app_id = created.json()["id"]

        # Empty body fails schema validation (required version binding) → 422
        blocked = await client.post(
            f"/api/v1/applications/{app_id}/external-submit",
            headers=headers,
            json={},
        )
        assert blocked.status_code in (400, 403, 422)

        # Explicit missing binding fields also rejected
        blocked2 = await client.post(
            f"/api/v1/applications/{app_id}/external-submit",
            headers=headers,
            json={
                "application_version_id": "00000000-0000-0000-0000-000000000001",
                "package_hash": "a" * 64,
            },
        )
        assert blocked2.status_code in (400, 403)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_full_approval_flow_allows_submit():
    client, headers = await _auth_client()
    try:
        created = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-approve-1"},
        )
        app_id = created.json()["id"]

        await _upload_and_associate(client, headers, app_id)

        elig = await client.post(f"/api/v1/applications/{app_id}/run-eligibility", headers=headers)
        assert elig.status_code == 200, elig.text
        assert elig.json()["status"] == "eligibility"

        draft = await client.post(f"/api/v1/applications/{app_id}/run-draft", headers=headers)
        assert draft.status_code == 200, draft.text
        assert draft.json()["status"] == "draft"

        freeze = await client.post(
            f"/api/v1/applications/{app_id}/versions",
            headers=headers,
            json={"freeze_note": "approval package"},
        )
        assert freeze.status_code == 200, freeze.text
        version = freeze.json()
        version_id = version["id"]
        package_hash = version["package_hash"]

        req = await client.post(
            f"/api/v1/applications/{app_id}/request-approval",
            headers=headers,
            json={
                "action": "external_submit",
                "application_version_id": version_id,
                "package_hash": package_hash,
            },
        )
        assert req.status_code == 200, req.text
        approval_token = req.json()["token"]
        assert req.json()["application_status"] == "pending_approval"

        mid = await client.post(
            f"/api/v1/applications/{app_id}/external-submit",
            headers=headers,
            json={
                "application_version_id": version_id,
                "package_hash": package_hash,
            },
        )
        assert mid.status_code == 403

        decided = await client.post(
            "/api/v1/applications/approvals/decide",
            headers=headers,
            json={"token": approval_token, "decide": "approved"},
        )
        assert decided.status_code == 200, decided.text
        assert decided.json()["application_status"] == "approved"

        submitted = await client.post(
            f"/api/v1/applications/{app_id}/external-submit",
            headers=headers,
            json={
                "note": "Founder confirmed package export",
                "application_version_id": version_id,
                "package_hash": package_hash,
            },
        )
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["status"] == "submitted"

        again = await client.post(
            f"/api/v1/applications/{app_id}/external-submit",
            headers=headers,
            json={
                "application_version_id": version_id,
                "package_hash": package_hash,
            },
        )
        assert again.status_code == 403
    finally:
        await client.aclose()
