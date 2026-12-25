"""R2: application_version_facts composite FK + provenance CHECK (migration 0023+).

Requires PostgreSQL with migrations through current head (20261225_0025).
Uses GRANTPILOT_RLS_DATABASE_URL (app role) for integrity assertions and
GRANTPILOT_DATABASE_URL (superuser) for catalog/revision checks when available.

The composite FK / CHECK constraints were introduced in 20261220_0023 and must
still hold after later additive migrations (0024 scan_status, 0025 scan_content_hash).
"""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql")

# Current alembic head after S1-03 quarantine migrations.
EXPECTED_ALEMBIC_HEAD = "20261225_0025"

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL (PostgreSQL with migrations through 0025)",
)


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def super_engine():
    if not SUPER_URL.startswith("postgresql"):
        pytest.skip("GRANTPILOT_DATABASE_URL required for catalog checks")
    eng = create_async_engine(SUPER_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _set_org(session: AsyncSession, org_id: str) -> None:
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org, false)"),
        {"org": org_id},
    )


async def _seed_org_graph(
    session: AsyncSession,
    *,
    org_id: str,
    label: str,
) -> dict[str, str]:
    """Seed one org's application + version + two docs + one confirmed fact.

    Caller must already have set the tenant GUC to org_id when using the app role.
    """
    opp_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    doc_a = str(uuid.uuid4())
    doc_b = str(uuid.uuid4())
    fact_id = str(uuid.uuid4())

    await session.execute(
        text(
            "INSERT INTO organisations (id, name) VALUES (:id, :name) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {"id": org_id, "name": f"AVF {label}"},
    )
    await session.execute(
        text(
            "INSERT INTO funding_opportunities "
            "(id, title, opportunity_type, verification_status, status, record_type) "
            "VALUES (:id, :title, 'grant', 'verified', 'active', 'open_call')"
        ),
        {"id": opp_id, "title": f"AVF Grant {label}"},
    )
    await session.execute(
        text(
            "INSERT INTO applications "
            "(id, organisation_id, opportunity_id, status) "
            "VALUES (:id, :org, :opp, 'draft')"
        ),
        {"id": app_id, "org": org_id, "opp": opp_id},
    )
    await session.execute(
        text(
            "INSERT INTO application_versions "
            "(id, organisation_id, application_id, version_number, status, package_hash) "
            "VALUES (:id, :org, :app, 1, 'frozen', :hash)"
        ),
        {"id": version_id, "org": org_id, "app": app_id, "hash": "a" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO documents "
            "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
            "VALUES (:id, :org, 'a.pdf', 'other', 1, :sk, :ch)"
        ),
        {"id": doc_a, "org": org_id, "sk": f"{org_id}/a.pdf", "ch": "b" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO documents "
            "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
            "VALUES (:id, :org, 'b.pdf', 'other', 1, :sk, :ch)"
        ),
        {"id": doc_b, "org": org_id, "sk": f"{org_id}/b.pdf", "ch": "c" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO document_facts "
            "(id, organisation_id, document_id, fact_key, fact_value, status) "
            "VALUES (:id, :org, :doc, 'reg', 'R-1', 'confirmed')"
        ),
        {"id": fact_id, "org": org_id, "doc": doc_a},
    )
    return {
        "org_id": org_id,
        "app_id": app_id,
        "version_id": version_id,
        "doc_a": doc_a,
        "doc_b": doc_b,
        "fact_id": fact_id,
    }


@pytest.mark.asyncio
async def test_constraints_exist_after_migration(super_engine):
    """Catalog-level shape checks (superuser; not RLS-sensitive)."""
    factory = _factory(super_engine)
    async with factory() as session:
        # Unique on document_facts (id, document_id, organisation_id)
        cols = (
            await session.execute(
                text(
                    """
                    SELECT a.attname::text
                    FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.conrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON true
                    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = u.attnum
                    WHERE n.nspname = 'public'
                      AND t.relname = 'document_facts'
                      AND c.conname = 'uq_document_facts_id_doc_org'
                      AND c.contype = 'u'
                    ORDER BY u.ord
                    """
                )
            )
        ).fetchall()
        assert [r[0] for r in cols] == ["id", "document_id", "organisation_id"]

        # CHECK on AVF
        ck = (
            await session.execute(
                text(
                    """
                    SELECT 1 FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.conrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    WHERE n.nspname = 'public'
                      AND t.relname = 'application_version_facts'
                      AND c.conname = 'ck_avf_fact_provenance_nullability'
                      AND c.contype = 'c'
                    """
                )
            )
        ).scalar()
        assert ck

        # Composite FK shape
        fk_local = (
            await session.execute(
                text(
                    """
                    SELECT a.attname::text
                    FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.conrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON true
                    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = u.attnum
                    WHERE n.nspname = 'public'
                      AND t.relname = 'application_version_facts'
                      AND c.conname = 'fk_avf_document_fact_doc_org'
                      AND c.contype = 'f'
                    ORDER BY u.ord
                    """
                )
            )
        ).fetchall()
        assert [r[0] for r in fk_local] == [
            "document_fact_id",
            "document_id",
            "organisation_id",
        ]
        fk_ref = (
            await session.execute(
                text(
                    """
                    SELECT n.nspname, t.relname, a.attname::text
                    FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.confrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    JOIN unnest(c.confkey) WITH ORDINALITY AS u(attnum, ord) ON true
                    JOIN pg_attribute a ON a.attrelid = c.confrelid AND a.attnum = u.attnum
                    WHERE c.conname = 'fk_avf_document_fact_doc_org'
                      AND c.contype = 'f'
                    ORDER BY u.ord
                    """
                )
            )
        ).fetchall()
        assert [(r[0], r[1]) for r in fk_ref] == [
            ("public", "document_facts"),
            ("public", "document_facts"),
            ("public", "document_facts"),
        ]
        assert [r[2] for r in fk_ref] == ["id", "document_id", "organisation_id"]

        rev = (
            await session.execute(text("SELECT version_num FROM alembic_version"))
        ).scalar()
        assert rev == EXPECTED_ALEMBIC_HEAD, (
            f"expected alembic head {EXPECTED_ALEMBIC_HEAD}, got {rev!r}"
        )


@pytest.mark.asyncio
async def test_valid_fact_document_org_accepted(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await _set_org(session, org_id)
        ids = await _seed_org_graph(session, org_id=org_id, label="valid")
        await session.commit()

        await session.execute(
            text(
                "INSERT INTO application_version_facts "
                "(id, organisation_id, version_id, document_fact_id, document_id, "
                " fact_key, fact_value, content_hash) "
                "VALUES (:id, :org, :ver, :fact, :doc, 'reg', 'R-1', :ch)"
            ),
            {
                "id": str(uuid.uuid4()),
                "org": ids["org_id"],
                "ver": ids["version_id"],
                "fact": ids["fact_id"],
                "doc": ids["doc_a"],
                "ch": "b" * 64,
            },
        )
        await session.commit()


@pytest.mark.asyncio
async def test_wrong_document_pairing_rejected(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await _set_org(session, org_id)
        ids = await _seed_org_graph(session, org_id=org_id, label="wrong-doc")
        await session.commit()

        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, :fact, :doc, 'reg', 'R-1', :ch)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids["org_id"],
                    "ver": ids["version_id"],
                    "fact": ids["fact_id"],
                    "doc": ids["doc_b"],
                    "ch": "c" * 64,
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_wrong_tenant_pairing_rejected(app_engine):
    """Org B version/doc are valid; composite FK must still reject org A fact."""
    factory = _factory(app_engine)
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())

    async with factory() as session:
        await _set_org(session, org_a)
        ids_a = await _seed_org_graph(session, org_id=org_a, label="tenant-A")
        await session.commit()

        await _set_org(session, org_b)
        ids_b = await _seed_org_graph(session, org_id=org_b, label="tenant-B")
        await session.commit()

        # Valid org B version + org B document, but fact belongs to org A
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, :fact, :doc, 'reg', 'R-1', :ch)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids_b["org_id"],
                    "ver": ids_b["version_id"],
                    "fact": ids_a["fact_id"],
                    "doc": ids_b["doc_a"],
                    "ch": "b" * 64,
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_missing_fact_rejected(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await _set_org(session, org_id)
        ids = await _seed_org_graph(session, org_id=org_id, label="missing-fact")
        await session.commit()

        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, :fact, :doc, 'reg', 'R-1', :ch)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids["org_id"],
                    "ver": ids["version_id"],
                    "fact": str(uuid.uuid4()),
                    "doc": ids["doc_a"],
                    "ch": "b" * 64,
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_nullable_provenance_accepted(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await _set_org(session, org_id)
        ids = await _seed_org_graph(session, org_id=org_id, label="nullable")
        await session.commit()

        await session.execute(
            text(
                "INSERT INTO application_version_facts "
                "(id, organisation_id, version_id, document_fact_id, document_id, "
                " fact_key, fact_value, content_hash) "
                "VALUES (:id, :org, :ver, NULL, NULL, 'snapshot', 'pure', '')"
            ),
            {"id": str(uuid.uuid4()), "org": ids["org_id"], "ver": ids["version_id"]},
        )
        await session.commit()


@pytest.mark.asyncio
async def test_partial_null_provenance_rejected(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await _set_org(session, org_id)
        ids = await _seed_org_graph(session, org_id=org_id, label="partial-null")
        await session.commit()

        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, :fact, NULL, 'reg', 'R-1', '')"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids["org_id"],
                    "ver": ids["version_id"],
                    "fact": ids["fact_id"],
                },
            )
            await session.commit()
        await session.rollback()

        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, NULL, :doc, 'reg', 'R-1', '')"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids["org_id"],
                    "ver": ids["version_id"],
                    "doc": ids["doc_a"],
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_populated_migration_rehearsal_artifacts(super_engine, app_engine):
    """After upgrade to current head: constraints still enforce integrity.

    CI runs alembic upgrade head before tests. This verifies the populated
    post-upgrade state: revision, constraint presence, and that a valid AVF
    row coexists with subsequent rejection of a wrong-document reference.
    """
    super_factory = _factory(super_engine)
    async with super_factory() as session:
        rev = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar()
        assert rev == EXPECTED_ALEMBIC_HEAD, (
            f"expected alembic head {EXPECTED_ALEMBIC_HEAD}, got {rev!r}"
        )

        # Seed a confirmed fact + version as superuser (bypasses RLS) to prove
        # existing rows remain queryable after 0023+ constraints exist.
        org_id = str(uuid.uuid4())
        opp_id = str(uuid.uuid4())
        app_id = str(uuid.uuid4())
        version_id = str(uuid.uuid4())
        doc_id = str(uuid.uuid4())
        fact_id = str(uuid.uuid4())
        avf_id = str(uuid.uuid4())

        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_id, "name": "Rehearsal Org"},
        )
        await session.execute(
            text(
                "INSERT INTO funding_opportunities "
                "(id, title, opportunity_type, verification_status, status, record_type) "
                "VALUES (:id, 'R', 'grant', 'verified', 'active', 'open_call')"
            ),
            {"id": opp_id},
        )
        await session.execute(
            text(
                "INSERT INTO applications "
                "(id, organisation_id, opportunity_id, status) "
                "VALUES (:id, :org, :opp, 'draft')"
            ),
            {"id": app_id, "org": org_id, "opp": opp_id},
        )
        await session.execute(
            text(
                "INSERT INTO application_versions "
                "(id, organisation_id, application_id, version_number, status, package_hash) "
                "VALUES (:id, :org, :app, 1, 'frozen', :hash)"
            ),
            {"id": version_id, "org": org_id, "app": app_id, "hash": "d" * 64},
        )
        await session.execute(
            text(
                "INSERT INTO documents "
                "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
                "VALUES (:id, :org, 'r.pdf', 'other', 1, :sk, :ch)"
            ),
            {"id": doc_id, "org": org_id, "sk": f"{org_id}/r.pdf", "ch": "e" * 64},
        )
        await session.execute(
            text(
                "INSERT INTO document_facts "
                "(id, organisation_id, document_id, fact_key, fact_value, status) "
                "VALUES (:id, :org, :doc, 'k', 'v', 'confirmed')"
            ),
            {"id": fact_id, "org": org_id, "doc": doc_id},
        )
        await session.execute(
            text(
                "INSERT INTO application_version_facts "
                "(id, organisation_id, version_id, document_fact_id, document_id, "
                " fact_key, fact_value, content_hash) "
                "VALUES (:id, :org, :ver, :fact, :doc, 'k', 'v', :ch)"
            ),
            {
                "id": avf_id,
                "org": org_id,
                "ver": version_id,
                "fact": fact_id,
                "doc": doc_id,
                "ch": "e" * 64,
            },
        )
        await session.commit()

        # Constraints still present at current head
        for name in (
            "uq_document_facts_id_doc_org",
            "ck_avf_fact_provenance_nullability",
            "fk_avf_document_fact_doc_org",
        ):
            found = (
                await session.execute(
                    text("SELECT 1 FROM pg_constraint WHERE conname = :n"),
                    {"n": name},
                )
            ).scalar()
            assert found, f"missing constraint {name}"

        # Wrong document pairing still rejected under app role
        app_factory = _factory(app_engine)
        async with app_factory() as app_session:
            await _set_org(app_session, org_id)
            with pytest.raises((IntegrityError, DBAPIError)):
                await app_session.execute(
                    text(
                        "INSERT INTO application_version_facts "
                        "(id, organisation_id, version_id, document_fact_id, document_id, "
                        " fact_key, fact_value, content_hash) "
                        "VALUES (:id, :org, :ver, :fact, :doc, 'k', 'v', :ch)"
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "org": org_id,
                        "ver": version_id,
                        "fact": fact_id,
                        "doc": str(uuid.uuid4()),  # non-matching document
                        "ch": "e" * 64,
                    },
                )
                await app_session.commit()
            await app_session.rollback()
