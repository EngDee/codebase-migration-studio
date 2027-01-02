"""API integration: upload → extract → confirm → proposal uses confirmed fact only."""
import io
import json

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
                id="opp-facts-1",
                title="Kenya Climate Adaptation Grant",
                funder="Example Foundation",
                source_url="https://example.org/grants/climate",
                opportunity_type="grant",
                verification_status="verified",
                record_type="open_call",
                countries="KE",
                sectors="Climate",
                summary="Support for climate adaptation cooperatives in Kenya.",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_confirmed_fact_appears_in_proposal_pending_rejected_do_not():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(
            client, email="facts-founder@example.com", organisation_name="Facts Coop"
        )
        headers = csrf_headers(data["csrf_token"])

        await client.put(
            "/api/v1/profile",
            headers=headers,
            json={
                "company_name": "Facts Coop",
                "country": "Kenya",
                "sector": "Climate & environment",
                "stage": "Early stage",
                "summary": "Climate cooperative.",
            },
        )

        content = (
            b"Company Profile\n"
            b"Registration Number: PVT-CONFIRMED99\n"
            b"Revenue: USD 50,000\n"
            b"Partner: Acme Research Ltd\n"
        )
        files = {"file": ("profile.txt", io.BytesIO(content), "text/plain")}
        up = await client.post(
            "/api/v1/documents",
            headers=headers,
            files=files,
            data={"category": "registration"},
        )
        assert up.status_code == 200, up.text
        doc_id = up.json()["id"]

        extracted = await client.post(
            f"/api/v1/documents/{doc_id}/extract", headers=headers
        )
        assert extracted.status_code == 200, extracted.text
        facts = extracted.json()
        assert facts, "expected extracted facts"

        reg_fact = next(f for f in facts if f["fact_key"] == "registration_number")
        fin_fact = next(f for f in facts if f["fact_key"] == "financial_figure")
        partner_fact = next(f for f in facts if f["fact_key"] == "partnership")

        c1 = await client.post(
            f"/api/v1/documents/facts/{reg_fact['id']}/confirm",
            headers=headers,
            json={"status": "confirmed"},
        )
        assert c1.status_code == 200
        r1 = await client.post(
            f"/api/v1/documents/facts/{fin_fact['id']}/confirm",
            headers=headers,
            json={"status": "rejected"},
        )
        assert r1.status_code == 200

        prop = await client.post(
            "/api/v1/agents/proposal",
            headers=headers,
            json={"opportunity_id": "opp-facts-1"},
        )
        assert prop.status_code == 200, prop.text
        body = prop.json()
        blob = json.dumps(body)
        assert "PVT-CONFIRMED99" in blob
        evidence_values = [
            (e.get("fact_value") or "")
            for e in (body.get("evidence_used") or [])
        ]
        assert any("PVT-CONFIRMED99" in v for v in evidence_values)
        assert not any("50,000" in v for v in evidence_values)
        assert not any("Acme Research" in v for v in evidence_values)

        facts_list = await client.get(f"/api/v1/documents/{doc_id}/facts")
        statuses = {f["id"]: f["status"] for f in facts_list.json()}
        assert statuses[partner_fact["id"]] == "pending"
