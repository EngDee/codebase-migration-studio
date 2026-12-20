"""R1/R2: evidence-object bytes must match frozen hashes at decide and consume.

Uses real object-storage path (put/get/delete). Does not simulate integrity by
only mutating manifest metadata.
"""
from __future__ import annotations

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app import storage as storage_service
from app.db import Base, SessionLocal, engine, init_db
from app.main import app as fastapi_app
from app.models import (
    Application,
    ApplicationVersion,
    ApplicationVersionDocument,
    ApprovalToken,
    Document,
    FundingOpportunity,
)
from app.services.application_versions import freeze_application_version
from app.services.package_hash import content_hash_bytes
from app.workflow import (
    consume_approval_for_external_action,
    decide_approval,
    issue_approval_token,
)
from tests.auth_helpers import register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _seed_app_with_doc(
    org_id: str, payload: bytes = b"gate-evidence-v1"
) -> tuple[str, str, str, str]:
    """Returns (application_id, document_id, storage_key, content_hash)."""
    content_hash = content_hash_bytes(payload)
    async with SessionLocal() as db:
        opp = FundingOpportunity(
            title="Object Gate Grant",
            funder="T",
            opportunity_type="grant",
            verification_status="verified",
            status="active",
            record_type="open_call",
        )
        db.add(opp)
        await db.flush()
        application = Application(
            organisation_id=org_id,
            opportunity_id=opp.id,
            status="draft",
            eligibility_json='{"score": 1}',
            draft_json='{"title": "D", "sections": [], "mode": "deterministic"}',
            quality_json='{"approved_for_pending": true}',
        )
        db.add(application)
        await db.flush()
        storage_key = f"{org_id}/{application.id}_gate.pdf"
        storage_service.get_backend().put_bytes(
            org_id, storage_key, payload, "application/pdf"
        )
        doc = Document(
            organisation_id=org_id,
            filename="gate.pdf",
            category="registration",
            size_bytes=len(payload),
            storage_key=storage_key,
            content_hash=content_hash,
        )
        db.add(doc)
        await db.commit()
        await db.refresh(application)
        await db.refresh(doc)
        return application.id, doc.id, storage_key, content_hash


@pytest.mark.asyncio
async def test_normal_approve_and_consume_when_objects_match():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="gate-ok@example.com")
        org_id = data["organisation_id"]
        app_id, doc_id, _, _ = await _seed_app_with_doc(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, app_id)
            version = await freeze_application_version(
                db,
                application=app_row,
                organisation_id=org_id,
                document_ids=[doc_id],
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            await db.commit()
            token_value = token.token
            vid, ph = version.id, version.package_hash

        async with SessionLocal() as db:
            decided = await decide_approval(
                db,
                token_value=token_value,
                organisation_id=org_id,
                decide="approved",
                decided_by=data["user_id"],
            )
            await db.commit()
            assert decided.status == "approved"

        async with SessionLocal() as db:
            consumed = await consume_approval_for_external_action(
                db,
                application_id=app_id,
                organisation_id=org_id,
                action="external_submit",
                application_version_id=vid,
                package_hash=ph,
            )
            await db.commit()
            assert consumed.status == "consumed"


@pytest.mark.asyncio
async def test_modified_object_after_freeze_blocks_approve():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="gate-mod-decide@example.com")
        org_id = data["organisation_id"]
        app_id, doc_id, storage_key, _ = await _seed_app_with_doc(
            org_id, b"original-gate-bytes"
        )

        async with SessionLocal() as db:
            app_row = await db.get(Application, app_id)
            version = await freeze_application_version(
                db,
                application=app_row,
                organisation_id=org_id,
                document_ids=[doc_id],
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            await db.commit()
            token_value = token.token

        # Tamper storage bytes after freeze (manifest unchanged)
        storage_service.get_backend().put_bytes(
            org_id, storage_key, b"tampered-gate-bytes", "application/pdf"
        )

        async with SessionLocal() as db:
            with pytest.raises(Exception) as exc:
                await decide_approval(
                    db,
                    token_value=token_value,
                    organisation_id=org_id,
                    decide="approved",
                    decided_by=data["user_id"],
                )
            assert "Evidence object integrity" in str(exc.value)
            # Token must remain pending
            row = (
                await db.execute(
                    select(ApprovalToken).where(ApprovalToken.token == token_value)
                )
            ).scalar_one()
            assert row.status == "pending"


@pytest.mark.asyncio
async def test_modified_object_after_approve_blocks_consume_token_unconsumed():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="gate-mod-consume@example.com")
        org_id = data["organisation_id"]
        app_id, doc_id, storage_key, _ = await _seed_app_with_doc(
            org_id, b"consume-original"
        )

        async with SessionLocal() as db:
            app_row = await db.get(Application, app_id)
            version = await freeze_application_version(
                db,
                application=app_row,
                organisation_id=org_id,
                document_ids=[doc_id],
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            await db.commit()
            token_value = token.token
            vid, ph = version.id, version.package_hash

        async with SessionLocal() as db:
            await decide_approval(
                db,
                token_value=token_value,
                organisation_id=org_id,
                decide="approved",
                decided_by=data["user_id"],
            )
            await db.commit()

        storage_service.get_backend().put_bytes(
            org_id, storage_key, b"consume-tampered", "application/pdf"
        )

        async with SessionLocal() as db:
            with pytest.raises(Exception) as exc:
                await consume_approval_for_external_action(
                    db,
                    application_id=app_id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=vid,
                    package_hash=ph,
                )
            assert "Evidence object integrity" in str(exc.value)
            row = (
                await db.execute(
                    select(ApprovalToken).where(ApprovalToken.token == token_value)
                )
            ).scalar_one()
            assert row.status == "approved"  # unconsumed


@pytest.mark.asyncio
async def test_deleted_object_blocks_consume():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="gate-del@example.com")
        org_id = data["organisation_id"]
        app_id, doc_id, storage_key, _ = await _seed_app_with_doc(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, app_id)
            version = await freeze_application_version(
                db,
                application=app_row,
                organisation_id=org_id,
                document_ids=[doc_id],
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            await decide_approval(
                db,
                token_value=token.token,
                organisation_id=org_id,
                decide="approved",
                decided_by=data["user_id"],
            )
            await db.commit()
            vid, ph, token_value = version.id, version.package_hash, token.token

        storage_service.get_backend().delete(org_id, storage_key)

        async with SessionLocal() as db:
            with pytest.raises(Exception) as exc:
                await consume_approval_for_external_action(
                    db,
                    application_id=app_id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=vid,
                    package_hash=ph,
                )
            assert "Evidence object integrity" in str(exc.value)
            row = (
                await db.execute(
                    select(ApprovalToken).where(ApprovalToken.token == token_value)
                )
            ).scalar_one()
            assert row.status == "approved"


@pytest.mark.asyncio
async def test_retry_succeeds_after_restoring_object():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="gate-retry@example.com")
        org_id = data["organisation_id"]
        original = b"retry-original-bytes"
        app_id, doc_id, storage_key, _ = await _seed_app_with_doc(org_id, original)

        async with SessionLocal() as db:
            app_row = await db.get(Application, app_id)
            version = await freeze_application_version(
                db,
                application=app_row,
                organisation_id=org_id,
                document_ids=[doc_id],
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            await decide_approval(
                db,
                token_value=token.token,
                organisation_id=org_id,
                decide="approved",
                decided_by=data["user_id"],
            )
            await db.commit()
            vid, ph = version.id, version.package_hash

        # Break then restore under versioning rules (same bytes as frozen)
        storage_service.get_backend().put_bytes(
            org_id, storage_key, b"broken", "application/pdf"
        )
        async with SessionLocal() as db:
            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=vid,
                    package_hash=ph,
                )

        storage_service.get_backend().put_bytes(
            org_id, storage_key, original, "application/pdf"
        )
        async with SessionLocal() as db:
            consumed = await consume_approval_for_external_action(
                db,
                application_id=app_id,
                organisation_id=org_id,
                action="external_submit",
                application_version_id=vid,
                package_hash=ph,
            )
            await db.commit()
            assert consumed.status == "consumed"


@pytest.mark.asyncio
async def test_cross_tenant_object_reference_rejected_at_verify_path():
    """Cross-tenant document rows surface as integrity failures (org-scoped)."""
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c1:
        a1 = await register_session(c1, email="gate-t1@example.com")
        org1 = a1["organisation_id"]
        app_id, doc_id, _, _ = await _seed_app_with_doc(org1)

        async with SessionLocal() as db:
            app_row = await db.get(Application, app_id)
            version = await freeze_application_version(
                db,
                application=app_row,
                organisation_id=org1,
                document_ids=[doc_id],
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=a1["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            await db.commit()
            token_value = token.token

    # Second org cannot decide with first org's token
    async with AsyncClient(transport=transport, base_url="http://test") as c2:
        a2 = await register_session(c2, email="gate-t2@example.com")
        async with SessionLocal() as db:
            with pytest.raises(Exception):
                await decide_approval(
                    db,
                    token_value=token_value,
                    organisation_id=a2["organisation_id"],
                    decide="approved",
                    decided_by=a2["user_id"],
                )


@pytest.mark.asyncio
async def test_cross_tenant_document_cannot_be_frozen_or_approved_for_foreign_app():
    """Direct regression: org A document cannot become evidence for org B version.

    Verifies:
    - Cross-tenant document association is rejected at freeze
    - Cross-tenant object bytes cannot be retrieved under the other org context
    - Failed foreign freeze leaves no version / approval token for that package
    """
    secret = b"org-a-secret-evidence"
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c1:
        a1 = await register_session(c1, email="x-tenant-doc-a@example.com")
        org_a = a1["organisation_id"]
        _, doc_a_id, storage_key_a, _ = await _seed_app_with_doc(org_a, secret)

    async with AsyncClient(transport=transport, base_url="http://test") as c2:
        a2 = await register_session(c2, email="x-tenant-doc-b@example.com")
        org_b = a2["organisation_id"]
        app_b_id, _, _, _ = await _seed_app_with_doc(org_b, b"org-b-own")

        # --- R2-A: storage isolation (narrow exceptions; assert secret not returned) ---
        backend = storage_service.get_backend()
        isolation_ok = False
        try:
            foreign_bytes = backend.get_bytes(org_b, storage_key_a)
        except HTTPException:
            # Expected: key prefix / org boundary denied
            isolation_ok = True
        except (OSError, FileNotFoundError, PermissionError):
            isolation_ok = True
        else:
            # If bytes are returned, they must not be org A's secret evidence
            assert foreign_bytes != secret, (
                "Org A's secret evidence bytes must not be readable under Org B context"
            )
            assert foreign_bytes is None or foreign_bytes == b"", (
                "Cross-tenant object bytes must not be readable under foreign org context"
            )
            isolation_ok = True
        assert isolation_ok, "Storage isolation check did not complete"

        # --- Attempt freeze with foreign document; must fail ---
        async with SessionLocal() as db:
            app_b = await db.get(Application, app_b_id)
            with pytest.raises(Exception) as exc:
                await freeze_application_version(
                    db,
                    application=app_b,
                    organisation_id=org_b,
                    document_ids=[doc_a_id],  # foreign document
                )
            msg = str(exc.value).lower()
            assert (
                "not accessible" in msg
                or "organisation" in msg
                or "400" in msg
                or "document" in msg
            ), f"Expected cross-tenant freeze rejection, got: {exc.value}"

            # R2-B: foreign-evidence freeze failure leaves no version or approval
            # token associated with a package containing the foreign document.
            versions = (
                await db.execute(
                    select(ApplicationVersion).where(
                        ApplicationVersion.application_id == app_b_id,
                        ApplicationVersion.organisation_id == org_b,
                    )
                )
            ).scalars().all()
            for v in versions:
                foreign_refs = (
                    await db.execute(
                        select(ApplicationVersionDocument).where(
                            ApplicationVersionDocument.version_id == v.id,
                            ApplicationVersionDocument.document_id == doc_a_id,
                        )
                    )
                ).scalars().all()
                assert not foreign_refs, (
                    "No ApplicationVersion may reference the foreign document after failed freeze"
                )

            tokens = (
                await db.execute(
                    select(ApprovalToken).where(
                        ApprovalToken.application_id == app_b_id,
                        ApprovalToken.organisation_id == org_b,
                    )
                )
            ).scalars().all()
            # No token should exist for this application yet (freeze never succeeded
            # with foreign evidence; we did not issue any token in this path).
            assert len(tokens) == 0, (
                "No approval token may exist for a foreign-evidence package"
            )
