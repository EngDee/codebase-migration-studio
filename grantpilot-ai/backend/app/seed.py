"""Idempotent demo seed — clearly marked SAMPLE data, not live grants."""
from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select

from app.db import SessionLocal, init_db
from app.models import FundingOpportunity, Membership, Organisation, StartupProfile, User
from app.security import hash_password

SAMPLE_OPPORTUNITIES = [
    {
        "id": "sample-opp-climate-001",
        "title": "[SAMPLE] Climate Adaptation Pilot Grant",
        "funder": "Sample Foundation (demo only)",
        "source_url": "https://example.org/sample/climate-adaptation",
        "opportunity_type": "grant",
        "summary": (
            "SAMPLE DATA FOR DEVELOPMENT ONLY. Not a real open call. "
            "Eligibility example: registered entities in East Africa working on climate adaptation."
        ),
        "verification_status": "sample",
    },
    {
        "id": "sample-opp-agritech-002",
        "title": "[SAMPLE] AgriTech Innovation Prize",
        "funder": "Sample Innovation Hub (demo only)",
        "source_url": "https://example.org/sample/agritech-prize",
        "opportunity_type": "prize",
        "summary": (
            "SAMPLE DATA FOR DEVELOPMENT ONLY. Instrument type: prize (not a grant). "
            "Do not submit real applications against this record."
        ),
        "verification_status": "sample",
    },
    {
        "id": "sample-opp-sme-loan-003",
        "title": "[SAMPLE] SME Working Capital Facility",
        "funder": "Sample Development Bank (demo only)",
        "source_url": "https://example.org/sample/sme-facility",
        "opportunity_type": "loan",
        "summary": (
            "SAMPLE DATA FOR DEVELOPMENT ONLY. Instrument type: loan (not a grant). "
            "Listed so the product can distinguish grants from debt."
        ),
        "verification_status": "sample",
    },
]

DEMO_EMAIL = "demo@grantpilot.local"
DEMO_PASSWORD = "demo-password-change-me"
DEMO_ORG_ID = "sample-org-demo-001"
DEMO_USER_ID = "sample-user-demo-001"


async def seed() -> None:
    await init_db()
    async with SessionLocal() as db:
        for row in SAMPLE_OPPORTUNITIES:
            existing = await db.get(FundingOpportunity, row["id"])
            if existing:
                for k, v in row.items():
                    setattr(existing, k, v)
            else:
                db.add(FundingOpportunity(**row))

        org = await db.get(Organisation, DEMO_ORG_ID)
        if not org:
            db.add(Organisation(id=DEMO_ORG_ID, name="[SAMPLE] Demo Coffee Cooperative"))
            await db.flush()

        user = await db.get(User, DEMO_USER_ID)
        if not user:
            by_email = await db.execute(select(User).where(User.email == DEMO_EMAIL))
            user = by_email.scalar_one_or_none()
        if not user:
            user = User(
                id=DEMO_USER_ID,
                email=DEMO_EMAIL,
                password_hash=hash_password(DEMO_PASSWORD),
                full_name="Demo Founder",
            )
            db.add(user)
            await db.flush()

        mem = await db.execute(
            select(Membership).where(
                Membership.user_id == user.id,
                Membership.organisation_id == DEMO_ORG_ID,
            )
        )
        if not mem.scalar_one_or_none():
            db.add(
                Membership(
                    id=str(uuid.uuid4()),
                    user_id=user.id,
                    organisation_id=DEMO_ORG_ID,
                    role="founder",
                )
            )

        prof = await db.execute(
            select(StartupProfile).where(StartupProfile.organisation_id == DEMO_ORG_ID)
        )
        if not prof.scalar_one_or_none():
            db.add(
                StartupProfile(
                    organisation_id=DEMO_ORG_ID,
                    company_name="[SAMPLE] Demo Coffee Cooperative",
                    country="Kenya",
                    sector="AgriTech",
                    stage="Seed",
                    summary="SAMPLE profile for local demos. Not a real applicant record.",
                )
            )

        await db.commit()
        print("Seed complete: sample opportunities + demo user demo@grantpilot.local")


def main() -> None:
    asyncio.run(seed())


if __name__ == "__main__":
    main()
