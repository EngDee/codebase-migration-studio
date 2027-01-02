"""Organisation role matrix — enforced in backend routes/services only.

Roles (membership.role):
  founder  — full operational authority within the organisation
  member   — can draft/edit evidence and request freeze/approval; cannot decide
             approvals, record external submission, or administer billing
  viewer   — read-only

Platform admin (user.is_platform_admin) is orthogonal and is checked where
platform-scoped routes already require it.
"""
from __future__ import annotations

from fastapi import HTTPException, status

# operation -> roles allowed
ROLE_MATRIX: dict[str, frozenset[str]] = {
    "evidence_confirm": frozenset({"founder", "member"}),
    "evidence_associate": frozenset({"founder", "member"}),
    "application_freeze": frozenset({"founder", "member"}),
    "approval_request": frozenset({"founder", "member"}),
    "approval_decide": frozenset({"founder"}),
    "external_submit_record": frozenset({"founder"}),
    "billing_admin": frozenset({"founder"}),
    "document_upload": frozenset({"founder", "member"}),
    "draft_edit": frozenset({"founder", "member"}),
}

ALL_ORG_ROLES = frozenset({"founder", "member", "viewer"})


def normalize_role(role: str | None) -> str:
    r = (role or "").strip().lower()
    if r in ALL_ORG_ROLES:
        return r
    # Legacy / unknown roles degrade to viewer (deny by default on restricted ops)
    return "viewer" if r else "viewer"


def role_allows(role: str | None, operation: str) -> bool:
    allowed = ROLE_MATRIX.get(operation)
    if allowed is None:
        return False
    return normalize_role(role) in allowed


def require_role(ctx: dict, operation: str) -> None:
    """Raise 403 if the caller's organisation role cannot perform *operation*."""
    role = ctx.get("role") if isinstance(ctx, dict) else None
    if not role_allows(role, operation):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{normalize_role(role)}' is not permitted to perform '{operation}'",
        )
