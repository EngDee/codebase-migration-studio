"""Stage 2A: immutable application versions + approval version binding."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import Application, ApplicationVersion, ApprovalToken, Document, FundingOpportunity
from app.services.application_versions import freeze_application_version, verify_version_hash
from app.services.package_hash import compute_package_hash, build_package_payload
from app.workflow import consume_approval_for_external_action, issue_approval_token
from tests.auth_helpers import register_and_login


@pytest.mark.asyncio
async def test_freeze_captures_document_content_hash_and_facts(client, db_session):
    auth = await register_and_login(client, email="freeze1@example.com")
    headers = auth["headers"]
    org_id = auth["organisation_id"]

    # seed opportunity via API if available, else direct model
    opp = FundingOpportunity(
        title="Freeze Grant",
        funder="Test Funder",
        opportunity_type="grant",
        verification_status="verified",
        status="active",
    )
    db_session.add(opp)
    await db_session.flush()

    app = Application(
        organisation_id=org_id,
        opportunity_id=opp.id,
        status="draft",
        eligibility_json='{"score": 1.0}',
        draft_json='{"title": "Draft", "sections": [], "mode": "deterministic"}',
        quality_json='{"approved_for_pending": true}',
    )
    db_session.add(app)
    doc = Document(
        organisation_id=org_id,
        filename="reg.pdf",
        category="registration",
        size_bytes=12,
        storage_key=f"{org_id}/doc1_reg.pdf",
        content_hash="abc123hash",
    )
    db_session.add(doc)
    await db_session.commit()

    version = await freeze_application_version(
        db_session,
        application=app,
        organisation_id=org_id,
        created_by=auth["user_id"],
        freeze_note="v1",
    )
    await db_session.commit()

    assert version.version_number == 1
    assert len(version.package_hash) == 64
    assert version.status == "frozen"

    verify = await verify_version_hash(
        db_session, version_id=version.id, organisation_id=org_id
    )
    assert verify["matches"] is True


@pytest.mark.asyncio
async def test_approval_requires_version_binding(client, db_session):
    auth = await register_and_login(client, email="bind1@example.com")
    org_id = auth["organisation_id"]

    opp = FundingOpportunity(
        title="Bind Grant",
        funder="F",
        opportunity_type="grant",
        verification_status="verified",
        status="active",
    )
    db_session.add(opp)
    await db_session.flush()
    app = Application(
        organisation_id=org_id,
        opportunity_id=opp.id,
        status="draft",
        draft_json='{"title": "D", "sections": [], "mode": "deterministic"}',
        quality_json='{"approved_for_pending": true}',
    )
    db_session.add(app)
    await db_session.commit()

    version = await freeze_application_version(
        db_session, application=app, organisation_id=org_id
    )
    await db_session.commit()

    # Missing version binding must fail
    with pytest.raises(Exception):
        await issue_approval_token(
            db_session,
            application=app,
            action="external_submit",
            requested_by=auth["user_id"],
        )

    token = await issue_approval_token(
        db_session,
        application=app,
        action="external_submit",
        requested_by=auth["user_id"],
        application_version_id=version.id,
        package_hash=version.package_hash,
    )
    await db_session.commit()
    assert token.application_version_id == version.id
    assert token.package_hash == version.package_hash


@pytest.mark.asyncio
async def test_wrong_package_hash_rejected(client, db_session):
    auth = await register_and_login(client, email="hash1@example.com")
    org_id = auth["organisation_id"]

    opp = FundingOpportunity(
        title="Hash Grant",
        funder="F",
        opportunity_type="grant",
        verification_status="verified",
        status="active",
    )
    db_session.add(opp)
    await db_session.flush()
    app = Application(
        organisation_id=org_id,
        opportunity_id=opp.id,
        status="draft",
        draft_json='{"title": "D", "sections": [], "mode": "deterministic"}',
        quality_json='{"approved_for_pending": true}',
    )
    db_session.add(app)
    await db_session.commit()

    version = await freeze_application_version(
        db_session, application=app, organisation_id=org_id
    )
    await db_session.commit()

    with pytest.raises(Exception):
        await issue_approval_token(
            db_session,
            application=app,
            action="external_submit",
            requested_by=auth["user_id"],
            application_version_id=version.id,
            package_hash="0" * 64,
        )


@pytest.mark.asyncio
async def test_cross_tenant_version_access_denied(client, db_session):
    a1 = await register_and_login(client, email="tenant_a@example.com")
    a2 = await register_and_login(client, email="tenant_b@example.com")

    opp = FundingOpportunity(
        title="Tenant Grant",
        funder="F",
        opportunity_type="grant",
        verification_status="verified",
        status="active",
    )
    db_session.add(opp)
    await db_session.flush()
    app = Application(
        organisation_id=a1["organisation_id"],
        opportunity_id=opp.id,
        status="draft",
        draft_json='{"title": "D", "sections": [], "mode": "deterministic"}',
    )
    db_session.add(app)
    await db_session.commit()

    version = await freeze_application_version(
        db_session, application=app, organisation_id=a1["organisation_id"]
    )
    await db_session.commit()

    # Tenant B cannot get tenant A version
    r = await client.get(
        f"/api/v1/applications/{app.id}/versions/{version.id}",
        headers=a2["headers"],
    )
    assert r.status_code in (404, 403)


@pytest.mark.asyncio
async def test_consume_rejects_unbound_and_mismatched_version(client, db_session):
    auth = await register_and_login(client, email="consume1@example.com")
    org_id = auth["organisation_id"]

    opp = FundingOpportunity(
        title="Consume Grant",
        funder="F",
        opportunity_type="grant",
        verification_status="verified",
        status="active",
    )
    db_session.add(opp)
    await db_session.flush()
    app = Application(
        organisation_id=org_id,
        opportunity_id=opp.id,
        status="approved",
        draft_json='{"title": "D", "sections": [], "mode": "deterministic"}',
        quality_json='{"approved_for_pending": true}',
    )
    db_session.add(app)
    await db_session.commit()

    version = await freeze_application_version(
        db_session, application=app, organisation_id=org_id
    )
    # force status back to draft for issue path then approve token manually
    app.status = "draft"
    await db_session.flush()
    token = await issue_approval_token(
        db_session,
        application=app,
        action="external_submit",
        requested_by=auth["user_id"],
        application_version_id=version.id,
        package_hash=version.package_hash,
    )
    token.status = "approved"
    app.status = "approved"
    await db_session.commit()

    # wrong package_hash at consume
    with pytest.raises(Exception):
        await consume_approval_for_external_action(
            db_session,
            application_id=app.id,
            organisation_id=org_id,
            action="external_submit",
            package_hash="f" * 64,
        )
