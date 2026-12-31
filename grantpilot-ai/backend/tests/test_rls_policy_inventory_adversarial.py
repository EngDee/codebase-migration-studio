"""P0-R3: adversarial structural checks for policy inventory matcher (no live DB required)."""
from __future__ import annotations

from app.services.rls_policy_inventory import (
    ALLOWED_USING_TRUE,
    evaluate_policies,
    _is_tenant_isolation_expr,
    _is_true_expr,
)


def test_accepts_plain_and_cast_equality():
    assert _is_tenant_isolation_expr(
        "organisation_id = current_setting('app.current_org_id', true)"
    )
    assert _is_tenant_isolation_expr(
        "(organisation_id)::text = current_setting('app.current_org_id'::text, true)"
    )
    assert _is_tenant_isolation_expr(
        "organisation_id = (current_setting('app.current_org_id', true))::character varying "
        "AND current_setting('app.current_org_id', true) IS NOT NULL "
        "AND current_setting('app.current_org_id', true) <> ''"
    )


def test_accepts_reversed_equality():
    assert _is_tenant_isolation_expr(
        "current_setting('app.current_org_id', true) = organisation_id"
    )


def test_rejects_true_and_or_true():
    assert not _is_tenant_isolation_expr("true")
    assert not _is_tenant_isolation_expr(
        "organisation_id = current_setting('app.current_org_id', true) OR true"
    )
    assert not _is_tenant_isolation_expr(
        "organisation_id = current_setting('app.current_org_id', true) OR (true)"
    )


def test_rejects_missing_parts_and_co_mention():
    assert not _is_tenant_isolation_expr("organisation_id IS NOT NULL")
    assert not _is_tenant_isolation_expr(
        "current_setting('app.current_org_id', true) IS NOT NULL"
    )
    assert not _is_tenant_isolation_expr(
        "organisation_id IS NOT NULL AND current_setting('app.current_org_id', true) IS NOT NULL"
    )


def test_evaluate_flags_extra_permissive_true():
    policies = [
        {
            "tablename": "documents",
            "policyname": "tenant_isolation",
            "using_expr": "organisation_id = current_setting('app.current_org_id', true)",
            "with_check_expr": "organisation_id = current_setting('app.current_org_id', true)",
            "permissive": "PERMISSIVE",
            "roles": "{public}",
            "cmd": "ALL",
            "schemaname": "public",
        },
        {
            "tablename": "documents",
            "policyname": "evil_open",
            "using_expr": "true",
            "with_check_expr": "true",
            "permissive": "PERMISSIVE",
            "roles": "{public}",
            "cmd": "ALL",
            "schemaname": "public",
        },
    ]
    result = evaluate_policies(policies)
    assert not result["ok"]
    assert any("evil_open" in x for x in result["unexpected_permissive"])


def test_outbox_exception_allowed():
    assert ("email_outbox", "worker_outbox_dispatch") in ALLOWED_USING_TRUE
    policies = [
        {
            "tablename": "email_outbox",
            "policyname": "tenant_isolation",
            "using_expr": "organisation_id = current_setting('app.current_org_id', true)",
            "with_check_expr": "organisation_id = current_setting('app.current_org_id', true)",
            "permissive": "PERMISSIVE",
            "roles": "{public}",
            "cmd": "ALL",
            "schemaname": "public",
        },
        {
            "tablename": "email_outbox",
            "policyname": "worker_outbox_dispatch",
            "using_expr": "true",
            "with_check_expr": "true",
            "permissive": "PERMISSIVE",
            "roles": "{grantpilot_worker}",
            "cmd": "ALL",
            "schemaname": "public",
        },
    ]
    result = evaluate_policies(policies)
    assert not any("worker_outbox_dispatch" in x for x in result["unexpected_permissive"])


def test_worker_scan_true_flagged():
    policies = [
        {
            "tablename": "document_scan_jobs",
            "policyname": "tenant_isolation",
            "using_expr": "organisation_id = current_setting('app.current_org_id', true)",
            "with_check_expr": "organisation_id = current_setting('app.current_org_id', true)",
            "permissive": "PERMISSIVE",
            "roles": "{public}",
            "cmd": "ALL",
            "schemaname": "public",
        },
        {
            "tablename": "document_scan_jobs",
            "policyname": "worker_scan_jobs",
            "using_expr": "true",
            "with_check_expr": "true",
            "permissive": "PERMISSIVE",
            "roles": "{grantpilot_worker}",
            "cmd": "ALL",
            "schemaname": "public",
        },
    ]
    result = evaluate_policies(policies)
    assert any("worker_scan" in x for x in result["unexpected_permissive"])


def test_is_true_expr_variants():
    assert _is_true_expr("true")
    assert _is_true_expr("(true)")
    assert _is_true_expr("TRUE::boolean")
    assert not _is_true_expr("organisation_id = true")
