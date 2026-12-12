"""Tenant isolation for saved opportunities and document metadata."""
import io
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from app.db import Base, engine, init_db, SessionLocal
from app.main import app
from app.models import FundingOpportunity


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    async with SessionLocal() as db:
        db.add(
            FundingOpportunity(
                id="opp-shared-1",
                title="Demo Climate Grant",
                funder="Example Foundation",
                source_url="https://example.org/grants/climate",
                opportunity_type="grant",
                verification_status="verified",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _register(client: AsyncClient, email: str, org: str) -> str:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123", "organisation_name": org},
    )
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


@pytest.mark.asyncio
async def test_saved_opportunity_is_per_tenant():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        token_a = await _register(client, "save-a@example.com", "Org A")
        token_b = await _register(client, "save-b@example.com", "Org B")

        save = await client.post(
            "/api/v1/saved-opportunities",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"opportunity_id": "opp-shared-1", "status": "reviewing", "notes": "A only"},
        )
        assert save.status_code == 200, save.text

        list_a = await client.get(
            "/api/v1/saved-opportunities",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        list_b = await client.get(
            "/api/v1/saved-opportunities",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert list_a.status_code == 200 and len(list_a.json()) == 1
        assert list_a.json()[0]["notes"] == "A only"
        assert list_b.status_code == 200 and list_b.json() == []


@pytest.mark.asyncio
async def test_document_list_is_tenant_scoped():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        token_a = await _register(client, "doc-a@example.com", "Doc Org A")
        token_b = await _register(client, "doc-b@example.com", "Doc Org B")

        files = {"file": ("pitch.txt", io.BytesIO(b"confidential pitch deck text"), "text/plain")}
        up = await client.post(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {token_a}"},
            files=files,
            data={"category": "plan"},
        )
        assert up.status_code == 200, up.text
        doc_id = up.json()["id"]

        list_a = await client.get(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        list_b = await client.get(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert len(list_a.json()) == 1
        assert list_b.json() == []

        # B cannot download A's document
        denied = await client.get(
            f"/api/v1/documents/{doc_id}/download",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert denied.status_code == 404
