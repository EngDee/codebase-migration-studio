"""Evidence integrity: confirmed-only facts, no cross-tenant leakage, no invented claims."""
import io
import json

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.agents.quality import review_draft
from app.agents.schemas import EvidenceRef, ProposalDraft, ProposalSection
from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FundingOpportunity


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    async with SessionLocal() as db:
        db.add(
            FundingOpportunity(
                id="opp-ev-1",
                title="Kenya Climate Grant",
                funder="Example",
                source_url="https://example.org/g",
                opportunity_type="grant",
                verification_status="verified",
                record_type="open_call",
                countries="KE",
                sectors="Climate",
                summary="Climate adaptation cooperatives.",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _register(client: AsyncClient, email: str, org: str) -> dict:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123", "organisation_name": org},
    )
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.asyncio
async def test_cross_org_cannot_access_facts_or_documents():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        a = await _register(client, "ev-a@example.com", "Org A")
        b = await _register(client, "ev-b@example.com", "Org B")
        ha = {"Authorization": f"Bearer {a['access_token']}"}
        hb = {"Authorization": f"Bearer {b['access_token']}"}

        files = {
            "file": (
                "secret.txt",
                io.BytesIO(b"Registration Number: PVT-SECRET-A\nRevenue: USD 99,000\n"),
                "text/plain",
            )
        }
        up = await client.post(
            "/api/v1/documents", headers=ha, files=files, data={"category": "registration"}
        )
        assert up.status_code == 200, up.text
        doc_id = up.json()["id"]

        extracted = await client.post(f"/api/v1/documents/{doc_id}/extract", headers=ha)
        assert extracted.status_code == 200
        facts = extracted.json()
        assert facts
        fact_id = facts[0]["id"]

        # B cannot list, extract, or confirm A's facts/docs
        assert (
            await client.get(f"/api/v1/documents/{doc_id}/facts", headers=hb)
        ).status_code == 404
        assert (
            await client.post(f"/api/v1/documents/{doc_id}/extract", headers=hb)
        ).status_code == 404
        assert (
            await client.post(
                f"/api/v1/documents/facts/{fact_id}/confirm",
                headers=hb,
                json={"status": "confirmed"},
            )
        ).status_code == 404
        assert (
            await client.get(f"/api/v1/documents/{doc_id}/download", headers=hb)
        ).status_code == 404

        # Confirm for A; B's proposal must not include the secret value
        await client.post(
            f"/api/v1/documents/facts/{fact_id}/confirm",
            headers=ha,
            json={"status": "confirmed"},
        )
        await client.put(
            "/api/v1/profile",
            headers=hb,
            json={
                "company_name": "Org B Co",
                "country": "Kenya",
                "sector": "Climate & environment",
                "summary": "B summary",
            },
        )
        prop_b = await client.post(
            "/api/v1/agents/proposal",
            headers=hb,
            json={"opportunity_id": "opp-ev-1"},
        )
        assert prop_b.status_code == 200, prop_b.text
        blob = json.dumps(prop_b.json())
        assert "PVT-SECRET-A" not in blob
        assert "99,000" not in blob


@pytest.mark.asyncio
async def test_proposal_evidence_survives_application_save_reload():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        a = await _register(client, "ev-save@example.com", "Save Org")
        h = {"Authorization": f"Bearer {a['access_token']}"}
        await client.put(
            "/api/v1/profile",
            headers=h,
            json={
                "company_name": "Save Coop",
                "country": "Kenya",
                "sector": "Climate & environment",
                "summary": "Adaptation cooperative.",
            },
        )
        files = {
            "file": (
                "profile.txt",
                io.BytesIO(b"Registration Number: PVT-SAVE-42\n"),
                "text/plain",
            )
        }
        up = await client.post(
            "/api/v1/documents", headers=h, files=files, data={"category": "registration"}
        )
        doc_id = up.json()["id"]
        facts = (
            await client.post(f"/api/v1/documents/{doc_id}/extract", headers=h)
        ).json()
        reg = next(f for f in facts if f["fact_key"] == "registration_number")
        await client.post(
            f"/api/v1/documents/facts/{reg['id']}/confirm",
            headers=h,
            json={"status": "confirmed"},
        )

        app_res = await client.post(
            "/api/v1/applications",
            headers=h,
            json={"opportunity_id": "opp-ev-1"},
        )
        assert app_res.status_code == 200, app_res.text
        app_id = app_res.json()["id"]

        draft_res = await client.post(
            f"/api/v1/applications/{app_id}/run-draft", headers=h
        )
        assert draft_res.status_code == 200, draft_res.text
        draft = json.loads(draft_res.json()["draft_json"])
        assert draft.get("evidence_used"), "expected evidence_used on generated draft"
        assert any(
            (e.get("fact_value") or "").find("PVT-SAVE-42") >= 0
            for e in draft["evidence_used"]
        )
        assert any(e.get("evidence_id") for e in draft["evidence_used"])

        # Save founder edits — evidence_used must persist
        sections = draft.get("sections") or []
        if sections:
            sections[0]["body"] = sections[0]["body"] + "\n[Founder note]"
        save = await client.put(
            f"/api/v1/applications/{app_id}/draft",
            headers=h,
            json={
                "title": draft.get("title"),
                "sections": [
                    {
                        "heading": s["heading"],
                        "body": s["body"],
                        "sources_used": s.get("sources_used") or ["profile"],
                        "gaps": s.get("gaps") or [],
                    }
                    for s in sections
                ],
            },
        )
        assert save.status_code == 200, save.text
        reloaded = json.loads(save.json()["draft_json"])
        assert reloaded.get("evidence_used"), "evidence_used must survive save"
        assert any(
            (e.get("fact_value") or "").find("PVT-SAVE-42") >= 0
            for e in reloaded["evidence_used"]
        )


def test_quality_blocks_unsupported_currency_without_evidence():
    draft = ProposalDraft(
        opportunity_id="opp-ev-1",
        title="Risky",
        instrument_type="grant",
        sections=[
            ProposalSection(
                heading="Budget",
                body="Total budget of USD 250000 for the project.",
                sources_used=["profile"],
                gaps=[],
            )
        ],
        gaps_summary=[],
        evidence_used=[],
    )
    review = review_draft(draft)
    assert review.approved_for_pending is False
    assert any(f.code == "currency_claim" for f in review.flags)


def test_quality_allows_currency_when_evidence_linked():
    draft = ProposalDraft(
        opportunity_id="opp-ev-1",
        title="Grounded",
        instrument_type="grant",
        sections=[
            ProposalSection(
                heading="Budget",
                body="Confirmed figure USD 50,000 from documents.",
                sources_used=["document"],
                gaps=[],
                evidence=[
                    EvidenceRef(
                        kind="document_fact",
                        evidence_id="fact-1",
                        document_id="doc-1",
                        fact_key="financial_figure",
                        fact_value="USD 50,000",
                    )
                ],
            )
        ],
        gaps_summary=[],
        evidence_used=[
            EvidenceRef(
                kind="document_fact",
                evidence_id="fact-1",
                document_id="doc-1",
                fact_key="financial_figure",
                fact_value="USD 50,000",
            )
        ],
    )
    review = review_draft(draft)
    assert not any(f.code == "currency_claim" and f.severity == "high" for f in review.flags)
