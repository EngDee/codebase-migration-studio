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
from app.services.evidence import filter_section_evidence_after_edit, validate_evidence_refs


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

        # Section-level evidence must be present on concept note
        concept = next(
            (s for s in draft["sections"] if s["heading"] == "Concept note"), None
        )
        assert concept is not None
        assert concept.get("evidence"), "expected section-level evidence on concept note"

        # Save founder edits — section + global evidence must persist when claim remains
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
        concept2 = next(
            (s for s in reloaded["sections"] if s["heading"] == "Concept note"), None
        )
        assert concept2 is not None
        assert concept2.get("evidence"), "section evidence must survive save when claim retained"
        assert any(
            (e.get("fact_value") or "").find("PVT-SAVE-42") >= 0
            for e in concept2["evidence"]
        )

        # Strip registration claim from body — section evidence for that value must drop
        stripped = [
            {
                "heading": s["heading"],
                "body": (
                    s["body"].replace("PVT-SAVE-42", "[removed]")
                    if s["heading"] == "Concept note"
                    else s["body"]
                ),
                "sources_used": s.get("sources_used") or ["profile"],
                "gaps": s.get("gaps") or [],
            }
            for s in reloaded["sections"]
        ]
        save2 = await client.put(
            f"/api/v1/applications/{app_id}/draft",
            headers=h,
            json={"title": reloaded.get("title"), "sections": stripped},
        )
        assert save2.status_code == 200, save2.text
        after = json.loads(save2.json()["draft_json"])
        concept3 = next(s for s in after["sections"] if s["heading"] == "Concept note")
        assert not any(
            (e.get("fact_value") or "").find("PVT-SAVE-42") >= 0
            for e in (concept3.get("evidence") or [])
        )


@pytest.mark.asyncio
async def test_validate_evidence_rejects_fabricated_and_cross_org_ids():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        a = await _register(client, "ev-val@example.com", "Val Org")
        h = {"Authorization": f"Bearer {a['access_token']}"}
        files = {
            "file": (
                "reg.txt",
                io.BytesIO(b"Registration Number: PVT-VAL-1\n"),
                "text/plain",
            )
        }
        up = await client.post(
            "/api/v1/documents", headers=h, files=files, data={"category": "registration"}
        )
        doc_id = up.json()["id"]
        facts = (await client.post(f"/api/v1/documents/{doc_id}/extract", headers=h)).json()
        reg = next(f for f in facts if f["fact_key"] == "registration_number")
        # Pending fact must not validate
        async with SessionLocal() as db:
            from app.models import Organisation

            org = (
                await db.execute(
                    __import__("sqlalchemy").select(Organisation).limit(1)
                )
            )
            # Use API path: reject, then try validate
        pending_refs = [
            EvidenceRef(
                kind="document_fact",
                evidence_id=reg["id"],
                document_id=doc_id,
                fact_key="registration_number",
                fact_value="PVT-VAL-1",
            )
        ]
        async with SessionLocal() as db:
            org_id = a["organisation_id"]
            valid_pending = await validate_evidence_refs(db, org_id, pending_refs)
            assert valid_pending == [], "pending facts must not validate as evidence"

        await client.post(
            f"/api/v1/documents/facts/{reg['id']}/confirm",
            headers=h,
            json={"status": "confirmed"},
        )
        async with SessionLocal() as db:
            org_id = a["organisation_id"]
            ok = await validate_evidence_refs(db, org_id, pending_refs)
            assert len(ok) == 1
            assert ok[0].evidence_id == reg["id"]

            # Fabricated id
            fake = [
                EvidenceRef(
                    kind="document_fact",
                    evidence_id="not-a-real-fact",
                    document_id=doc_id,
                    fact_key="registration_number",
                    fact_value="PVT-VAL-1",
                )
            ]
            assert await validate_evidence_refs(db, org_id, fake) == []

            # Mismatched document_id
            mismatch = [
                EvidenceRef(
                    kind="document_fact",
                    evidence_id=reg["id"],
                    document_id="wrong-doc",
                    fact_key="registration_number",
                    fact_value="PVT-VAL-1",
                )
            ]
            assert await validate_evidence_refs(db, org_id, mismatch) == []

            # Cross-org: use another org id
            other = await validate_evidence_refs(db, "other-org-id", pending_refs)
            assert other == []


def test_filter_section_evidence_drops_removed_claims():
    prev = [
        {
            "kind": "document_fact",
            "evidence_id": "f1",
            "fact_value": "PVT-1",
        }
    ]
    kept = filter_section_evidence_after_edit(prev, "body with PVT-1", body_unchanged=False)
    assert len(kept) == 1
    dropped = filter_section_evidence_after_edit(prev, "body without claim", body_unchanged=False)
    assert dropped == []
    unchanged = filter_section_evidence_after_edit(prev, "anything", body_unchanged=True)
    assert len(unchanged) == 1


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
