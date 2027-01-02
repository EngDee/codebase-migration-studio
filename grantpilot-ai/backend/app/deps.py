"""Shared FastAPI dependencies and helpers."""
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db, set_tenant_guc
from app.middleware.rbac_gate import match_operation
from app.models import AuditEvent
from app.rbac import require_role
from app.security import get_current_context as _get_current_context

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_context(
    request: Request,
    ctx: dict = Depends(_get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Auth context + set RLS GUC + enforce organisation role matrix on restricted paths."""
    await set_tenant_guc(db, ctx["organisation_id"])
    op = match_operation(request.method, request.url.path)
    if op:
        require_role(ctx, op)
    return ctx


CurrentContext = Annotated[dict[str, str], Depends(get_current_context)]


async def write_audit(
    db: AsyncSession,
    action: str,
    org_id: str | None,
    user_id: str | None,
    detail: str | None = None,
) -> None:
    db.add(
        AuditEvent(
            organisation_id=org_id,
            user_id=user_id,
            action=action,
            detail=detail,
        )
    )
