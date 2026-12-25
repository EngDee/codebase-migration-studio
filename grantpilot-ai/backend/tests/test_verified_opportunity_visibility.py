"""Discovery → verify → founder list visibility (S1-08 identity integrity)."""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.discovery.hunter import run_grant_hunter
from app.main import app
from app.models import FundingOpportunity, User
from app.services.opportunity_gate import opportunity_visible_in_list
from tests.auth_helpers import csrf_headers, register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_fixture_discovery_creates_unverified_open_call():
    async with SessionLocal() as db:
        result = await run_grant_hunter(db, use_fixtures=True)
        assert result["status"] in ("ok", "partial")
        rows = list((await db.execute(select(FundingOpportunity))).scalars().all())
        unverified_open = [
            r
            for r in rows
            if (r.verification_status or "").lower() == "unverified"
            and (r.record_type or "").lower() == "open_call"
            and (r.source_url or "").strip()
        ]
        assert unverified_open, (
            "fixture discovery must yield at least one unverified open_call with source_url"
        )
        # Identity stable across re-run
        first_id = unverified_open[0].id
        await run_grant_hunter(db, use_fixtures=True)
        again = await db.get(FundingOpportunity, first_id)
        assert again is not None
        assert again.id == first_id


@pytest.mark.asyncio
async def test_verify_preserves_id_and_founder_list_visibility():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        session = await register_session(
            client, email="vis-admin@example.com", organisation_name="Vis Org"
        )
        headers = csrf_headers(session["csrf_token"])

        async with SessionLocal() as db:
            user = (
                await db.execute(select(User).where(User.email == "vis-admin@example.com"))
            ).scalar_one()
            user.is_platform_admin = True
            await db.commit()

            result = await run_grant_hunter(db, use_fixtures=True)
            assert result["created"] + result["updated"] >= 1

            candidate = (
                await db.execute(
                    select(FundingOpportunity).where(
                        FundingOpportunity.verification_status == "unverified",
                        FundingOpportunity.record_type == "open_call",
                    )
                )
            ).scalars().first()
            assert candidate is not None, "need unverified open_call from fixtures"
            opp_id = candidate.id
            assert not opportunity_visible_in_list(candidate)

        verify = await client.post(
            f"/api/v1/admin/verification/queue/{opp_id}",
            headers=headers,
            json={
                "decision": "verified",
                "notes": "visibility regression",
                "official_source_ok": True,
                "official_page_ok": True,
                "applications_open": True,
                "deadline_checked": True,
                "eligibility_checked": True,
                "instrument_checked": True,
                "application_route_checked": True,
            },
        )
        assert verify.status_code == 200, verify.text
        body = verify.json()
        assert body["id"] == opp_id
        assert body["verification_status"] == "verified"

        listed = await client.get("/api/v1/opportunities")
        assert listed.status_code == 200, listed.text
        ids = {row["id"] for row in listed.json()}
        assert opp_id in ids, "verified open_call must appear in founder opportunities list"

        # Tenant isolation: other org still cannot use a private filter; list is global catalog
        # but applications remain org-scoped. Second org can see catalog (by design).
        async with AsyncClient(transport=transport, base_url="http://test") as client_b:
            await register_session(
                client_b, email="vis-other@example.com", organisation_name="Other Org"
            )
            listed_b = await client_b.get("/api/v1/opportunities")
            assert listed_b.status_code == 200
            assert opp_id in {row["id"] for row in listed_b.json()}
