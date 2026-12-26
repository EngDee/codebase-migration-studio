"""R3: HTTP evidence-object byte verification (distinct from package-manifest hash)."""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app import storage as storage_service
from app.db import Base, SessionLocal, engine, init_db
from app.main import app as fastapi_app
from app.models import Application, ApplicationDocument, Document, FundingOpportunity, StartupProfile
from app.services.package_hash import content_hash_bytes
from tests.auth_helpers import csrf_headers, register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _seed_with_stored_doc(org_id: str, payload: bytes = b"evidence-bytes-v1") -> tuple[str, str, str]:
    """Returns (application_id, document_id, content_hash).

    Creates ApplicationDocument association so freeze can use saved evidence.
    Seeds StartupProfile required by run-draft.
    """
    content_hash = content_hash_bytes(payload)
    async with SessionLocal() as db:
        existing = (
            await db.execute(
                __import__("sqlalchemy").select(StartupProfile).where(
                    StartupProfile.organisation_id == org_id
                )
            )
        ).scalar_one_or_none()
        if not existing:
            db.add(
                StartupProfile(
                    organisation_id=org_id,
                    company_name="Object Integrity Co",
                    country="KE",
                    sector="Climate",
                    stage="Early stage",
                    summary="Evidence object integrity test organisation.",
                )
            )
        opp = FundingOpportunity(
            title="Object Integrity Grant",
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
            draft_json=None,
            quality_json=None,
        )
        db.add(application)
        await db.flush()
        storage_key = f"{org_id}/{application.id}_ev.pdf"
        storage_service.get_backend().put_bytes(org_id, storage_key, payload, "application/pdf")
        doc = Document(
            organisation_id=org_id,
            filename="ev.pdf",
            category="registration",
            size_bytes=len(payload),
            storage_key=storage_key,
            content_hash=content_hash,
        )
        db.add(doc)
        await db.flush()
        db.add(
            ApplicationDocument(
                organisation_id=org_id,
                application_id=application.id,
                document_id=doc.id,
                role="registration",
            )
        )
        await db.commit()
        await db.refresh(application)
        await db.refresh(doc)
        return application.id, doc.id, content_hash


async def _draft_and_freeze(
    client: AsyncClient, headers: dict[str, str], app_id: str
) -> str:
    """Run draft then freeze without document_ids; return version_id."""
    draft = await client.post(
        f"/api/v1/applications/{app_id}/run-draft",
        headers=headers,
    )
    assert draft.status_code == 200, draft.text
    freeze = await client.post(
        f"/api/v1/applications/{app_id}/versions",
        headers=headers,
        json={"freeze_note": "object integrity"},
    )
    assert freeze.status_code == 200, freeze.text
    return freeze.json()["id"]


@pytest.mark.asyncio
async def test_verify_objects_all_match():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="objok@example.com")
        headers = csrf_headers(data["csrf_token"])
        app_id, doc_id, _ = await _seed_with_stored_doc(data["organisation_id"])

        version_id = await _draft_and_freeze(client, headers, app_id)

        # Manifest verification
        mh = await client.post(
            f"/api/v1/applications/{app_id}/versions/{version_id}/verify-hash",
            headers=headers,
        )
        assert mh.status_code == 200
        assert mh.json()["integrity_scope"] == "package_manifest"
        assert mh.json()["matches"] is True

        # Object-byte verification
        ov = await client.post(
            f"/api/v1/applications/{app_id}/versions/{version_id}/verify-objects",
            headers=headers,
        )
        assert ov.status_code == 200, ov.text
        body = ov.json()
        assert body["integrity_scope"] == "evidence_object_bytes"
        assert body["all_match"] is True
        assert body["documents"][0]["matches"] is True


@pytest.mark.asyncio
async def test_verify_objects_missing_object_bytes():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="objmiss@example.com")
        headers = csrf_headers(data["csrf_token"])
        org_id = data["organisation_id"]
        app_id, doc_id, _ = await _seed_with_stored_doc(org_id)

        version_id = await _draft_and_freeze(client, headers, app_id)

        async with SessionLocal() as db:
            doc = await db.get(Document, doc_id)
            assert doc is not None
            storage_service.get_backend().delete(org_id, doc.storage_key)

        ov = await client.post(
            f"/api/v1/applications/{app_id}/versions/{version_id}/verify-objects",
            headers=headers,
        )
        assert ov.status_code == 200
        body = ov.json()
        assert body["integrity_scope"] == "evidence_object_bytes"
        assert body["all_match"] is False
        assert body["documents"][0]["status"] == "missing_object"


@pytest.mark.asyncio
async def test_verify_objects_modified_bytes():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="objmod@example.com")
        headers = csrf_headers(data["csrf_token"])
        org_id = data["organisation_id"]
        app_id, doc_id, _ = await _seed_with_stored_doc(org_id, b"original-bytes")

        version_id = await _draft_and_freeze(client, headers, app_id)

        async with SessionLocal() as db:
            doc = await db.get(Document, doc_id)
            assert doc is not None
            storage_service.get_backend().put_bytes(
                org_id, doc.storage_key, b"tampered-bytes", "application/pdf"
            )

        ov = await client.post(
            f"/api/v1/applications/{app_id}/versions/{version_id}/verify-objects",
            headers=headers,
        )
        assert ov.status_code == 200
        body = ov.json()
        assert body["integrity_scope"] == "evidence_object_bytes"
        assert body["all_match"] is False
        assert body["documents"][0]["status"] == "hash_mismatch"


@pytest.mark.asyncio
async def test_verify_objects_missing_document_row():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="objrow@example.com")
        headers = csrf_headers(data["csrf_token"])
        org_id = data["organisation_id"]
        app_id, doc_id, _ = await _seed_with_stored_doc(org_id)

        version_id = await _draft_and_freeze(client, headers, app_id)

        async with SessionLocal() as db:
            doc = await db.get(Document, doc_id)
            assert doc is not None
            storage_service.get_backend().delete(org_id, doc.storage_key)
            await db.delete(doc)
            await db.commit()

        ov = await client.post(
            f"/api/v1/applications/{app_id}/versions/{version_id}/verify-objects",
            headers=headers,
        )
        assert ov.status_code == 200
        body = ov.json()
        assert body["all_match"] is False
        assert body["documents"][0]["status"] == "missing_document_row"


@pytest.mark.asyncio
async def test_verify_objects_wrong_application_relationship():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="objrel@example.com")
        headers = csrf_headers(data["csrf_token"])
        org_id = data["organisation_id"]
        app_id, doc_id, _ = await _seed_with_stored_doc(org_id)

        version_id = await _draft_and_freeze(client, headers, app_id)

        other_app = await _seed_with_stored_doc(org_id)
        other_app_id = other_app[0]

        ov = await client.post(
            f"/api/v1/applications/{other_app_id}/versions/{version_id}/verify-objects",
            headers=headers,
        )
        assert ov.status_code == 404


@pytest.mark.asyncio
async def test_verify_objects_cross_tenant_denied():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c1:
        a1 = await register_session(c1, email="objtenant1@example.com")
        headers1 = csrf_headers(a1["csrf_token"])
        app_id, doc_id, _ = await _seed_with_stored_doc(a1["organisation_id"])
        version_id = await _draft_and_freeze(c1, headers1, app_id)

    async with AsyncClient(transport=transport, base_url="http://test") as c2:
        a2 = await register_session(c2, email="objtenant2@example.com")
        headers2 = csrf_headers(a2["csrf_token"])
        ov = await c2.post(
            f"/api/v1/applications/{app_id}/versions/{version_id}/verify-objects",
            headers=headers2,
        )
        assert ov.status_code in (403, 404)
