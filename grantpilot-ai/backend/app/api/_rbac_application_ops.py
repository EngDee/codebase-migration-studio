"""RBAC guards for application workflow routes (S2A-FI-05)."""
from __future__ import annotations

from app.rbac import require_role


def require_evidence_associate(ctx: dict) -> None:
    require_role(ctx, "evidence_associate")


def require_application_freeze(ctx: dict) -> None:
    require_role(ctx, "application_freeze")


def require_draft_edit(ctx: dict) -> None:
    require_role(ctx, "draft_edit")


def require_approval_request(ctx: dict) -> None:
    require_role(ctx, "approval_request")


def require_approval_decide(ctx: dict) -> None:
    require_role(ctx, "approval_decide")


def require_external_submit_record(ctx: dict) -> None:
    require_role(ctx, "external_submit_record")
