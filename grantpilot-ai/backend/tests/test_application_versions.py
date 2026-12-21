"""Stage 2A: immutable application versions + approval version binding."""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.main import app as fastapi_app
from app.models import Application, ApplicationDocument, Document, FundingOpportunity
from app.services.application_versions import freeze_application_version, verify_version_hash
from app.workflow import consume_approval_for_external_action, issue_approval_token
from tests.auth_helpers import csrf_headers, register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _seed_app(org_id: str, *, status: str = "draft") -> tuple[Application, FundingOpportunity]:
    async with SessionLocal() as db:
        opp = FundingOpportunity(
            title="Freeze Grant",
            funder="Test Funder",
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
            status=status,
            eligibility_json='{"score": 1.0}',
            draft_json='{"title": "Draft", "sections": [], "mode": "deterministic"}',
            quality_json='{"approved_for_pending": true}',
        )
        db.add(application)
        await db.commit()
        await db.refresh(application)
        await db.refresh(opp)
        return application, opp


async def _associate_docs(
    db, *,
    application_id: str,
    organisation_id: str,
    document_ids: list[str],
) -> None:
    """Create ApplicationDocument rows (mirrors PUT /applications/{id}/documents)."""
    for doc_id in document_ids:
        db.add(
            ApplicationDocument(
                organisation_id=organisation_id,
                application_id=application_id,
                document_id=doc_id,
                role="other",
            )
        )
    await db.flush()


@pytest.mark.asyncio
async def test_freeze_selected_documents_only():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="freeze1@example.com")
        org_id = data["organisation_id"]

        application, _ = await _seed_app(org_id)

        async with SessionLocal() as db:
            doc_in = Document(
                organisation_id=org_id,
                filename="reg.pdf",
                category="registration",
                size_bytes=12,
                storage_key=f"{org_id}/doc1_reg.pdf",
                content_hash="a" * 64,
            )
            doc_other = Document(
                organisation_id=org_id,
                filename="other.pdf",
                category="other",
                size_bytes=4,
                storage_key=f"{org_id}/doc2_other.pdf",
                content_hash="b" * 64,
            )
            db.add(doc_in)
            db.add(doc_other)
            await db.commit()
            await db.refresh(doc_in)
            await db.refresh(doc_other)

            # Only associate doc_in — freeze must use saved associations only
            await _associate_docs(
                db,
                application_id=application.id,
                organisation_id=org_id,
                document_ids=[doc_in.id],
            )

            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db,
                application=app_row,
                organisation_id=org_id,
                created_by=data["user_id"],
                freeze_note="v1",
            )
            await db.commit()

            assert version.version_number == 1
            assert len(version.package_hash) == 64

            from app.models import ApplicationVersionDocument

            docs = (
                await db.execute(
                    select(ApplicationVersionDocument).where(
                        ApplicationVersionDocument.version_id == version.id
                    )
                )
            ).scalars().all()
            assert len(docs) == 1
            assert docs[0].document_id == doc_in.id

            verify = await verify_version_hash(
                db, version_id=version.id, organisation_id=org_id
            )
            assert verify["matches"] is True
            assert verify["integrity_scope"] == "package_manifest"
            assert verify["budget_in_scope"] is False


@pytest.mark.asyncio
async def test_freeze_rejects_document_ids_kwarg():
    """document_ids must not be accepted on freeze (fail closed)."""
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="freeze_reject@example.com")
        org_id = data["organisation_id"]
        application, _ = await _seed_app(org_id)

        async with SessionLocal() as db:
            doc = Document(
                organisation_id=org_id,
                filename="reg.pdf",
                category="registration",
                size_bytes=12,
                storage_key=f"{org_id}/rej.pdf",
                content_hash="c" * 64,
            )
            db.add(doc)
            await db.commit()
            await db.refresh(doc)
            await _associate_docs(
                db,
                application_id=application.id,
                organisation_id=org_id,
                document_ids=[doc.id],
            )
            app_row = await db.get(Application, application.id)
            with pytest.raises(Exception):
                await freeze_application_version(
                    db,
                    application=app_row,
                    organisation_id=org_id,
                    document_ids=[doc.id],
                )


@pytest.mark.asyncio
async def test_freeze_rejects_empty_associations():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="freeze_empty@example.com")
        org_id = data["organisation_id"]
        application, _ = await _seed_app(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            with pytest.raises(Exception):
                await freeze_application_version(
                    db,
                    application=app_row,
                    organisation_id=org_id,
                )


@pytest.mark.asyncio
async def test_approval_requires_version_binding():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="bind1@example.com")
        org_id = data["organisation_id"]
        application, _ = await _seed_app(org_id)

        async with SessionLocal() as db:
            doc = Document(
                organisation_id=org_id,
                filename="bind.pdf",
                category="other",
                size_bytes=8,
                storage_key=f"{org_id}/bind.pdf",
                content_hash="d" * 64,
            )
            db.add(doc)
            await db.commit()
            await db.refresh(doc)
            await _associate_docs(
                db,
                application_id=application.id,
                organisation_id=org_id,
                document_ids=[doc.id],
            )

            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db, application=app_row, organisation_id=org_id
            )
            await db.commit()

            with pytest.raises(Exception):
                await issue_approval_token(
                    db,
                    application=app_row,
                    action="external_submit",
                    requested_by=data["user_id"],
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
            assert token.application_version_id == version.id
            assert token.package_hash == version.package_hash


@pytest.mark.asyncio
async def test_wrong_package_hash_rejected():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="hash1@example.com")
        org_id = data["organisation_id"]
        application, _ = await _seed_app(org_id)

        async with SessionLocal() as db:
            doc = Document(
                organisation_id=org_id,
                filename="hash.pdf",
                category="other",
                size_bytes=8,
                storage_key=f"{org_id}/hash.pdf",
                content_hash="e" * 64,
            )
            db.add(doc)
            await db.commit()
            await db.refresh(doc)
            await _associate_docs(
                db,
                application_id=application.id,
                organisation_id=org_id,
                document_ids=[doc.id],
            )

            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db, application=app_row, organisation_id=org_id
            )
            await db.commit()

            with pytest.raises(Exception):
                await issue_approval_token(
                    db,
                    application=app_row,
                    action="external_submit",
                    requested_by=data["user_id"],
                    application_version_id=version.id,
                    package_hash="0" * 64,
                )


@pytest.mark.asyncio
async def test_cross_tenant_version_access_denied():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c1:
        a1 = await register_session(c1, email="tenant_a@example.com")
        application, _ = await _seed_app(a1["organisation_id"])

        async with SessionLocal() as db:
            doc = Document(
                organisation_id=a1["organisation_id"],
                filename="ta.pdf",
                category="other",
                size_bytes=4,
                storage_key=f"{a1['organisation_id']}/ta.pdf",
                content_hash="f" * 64,
            )
            db.add(doc)
            await db.commit()
            await db.refresh(doc)
            await _associate_docs(
                db,
                application_id=application.id,
                organisation_id=a1["organisation_id"],
                document_ids=[doc.id],
            )
            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db,
                application=app_row,
                organisation_id=a1["organisation_id"],
            )
            await db.commit()
            version_id = version.id
            app_id = application.id

    async with AsyncClient(transport=transport, base_url="http://test") as c2:
        a2 = await register_session(c2, email="tenant_b@example.com")
        headers2 = csrf_headers(a2["csrf_token"])
        r = await c2.get(
            f"/api/v1/applications/{app_id}/versions/{version_id}",
            headers=headers2,
        )
        assert r.status_code in (404, 403)


@pytest.mark.asyncio
async def test_consume_requires_exact_version_binding():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="consume1@example.com")
        org_id = data["organisation_id"]
        application, _ = await _seed_app(org_id, status="draft")

        async with SessionLocal() as db:
            doc = Document(
                organisation_id=org_id,
                filename="consume.pdf",
                category="other",
                size_bytes=4,
                storage_key=f"{org_id}/consume.pdf",
                content_hash="1" * 64,
            )
            db.add(doc)
            await db.commit()
            await db.refresh(doc)
            await _associate_docs(
                db,
                application_id=application.id,
                organisation_id=org_id,
                document_ids=[doc.id],
            )

            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db, application=app_row, organisation_id=org_id
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            token.status = "approved"
            app_row.status = "approved"
            await db.commit()

            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_row.id,
                    organisation_id=org_id,
                    action="external_submit",
                    package_hash="f" * 64,
                )

            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_row.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=version.id,
                    package_hash="f" * 64,
                )
