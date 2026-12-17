"""Tenant isolation for saved opportunities and document metadata."""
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


@pytest.mark.asyncio
async def test_saved_opportunity_is_per_tenant():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client_a:
        async with AsyncClient(transport=transport, base_url="http://test") as client_b:
            a = await register_session(client_a, email="save-a@example.com", organisation_name="Org A")
            b = await register_session(client_b, email="save-b@example.com", organisation_name="Org B")
            ha = csrf_headers(a["csrf_token"])

            save = await client_a.post(
                "/api/v1/saved-opportunities",
                headers=ha,
                json={"opportunity_id": "opp-shared-1", "status": "reviewing", "notes": "A only"},
            )
            assert save.status_code == 200, save.text

            list_a = await client_a.get("/api/v1/saved-opportunities")
            list_b = await client_b.get("/api/v1/saved-opportunities")
            assert list_a.status_code == 200 and len(list_a.json()) == 1
            assert list_a.json()[0]["notes"] == "A only"
            assert list_b.status_code == 200 and list_b.json() == []


@pytest.mark.asyncio
async def test_document_list_is_tenant_scoped():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client_a:
        async with AsyncClient(transport=transport, base_url="http://test") as client_b:
            a = await register_session(client_a, email="doc-a@example.com", organisation_name="Doc Org A")
            await register_session(client_b, email="doc-b@example.com", organisation_name="Doc Org B")
            ha = csrf_headers(a["csrf_token"])

            files = {"file": ("pitch.txt", io.BytesIO(b"confidential pitch deck text"), "text/plain")}
            up = await client_a.post(
                "/api/v1/documents",
                headers=ha,
                files=files,
                data={"category": "plan"},
            )
            assert up.status_code == 200, up.text
            doc_id = up.json()["id"]

            list_a = await client_a.get("/api/v1/documents")
            list_b = await client_b.get("/api/v1/documents")
            assert len(list_a.json()) == 1
            assert list_b.json() == []

            denied = await client_b.get(f"/api/v1/documents/{doc_id}/download")
            assert denied.status_code == 404
