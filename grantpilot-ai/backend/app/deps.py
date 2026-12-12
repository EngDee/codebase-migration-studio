"""Shared FastAPI dependencies and helpers."""
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db, set_tenant_guc
from app.models import AuditEvent
from app.security import get_current_context as _get_current_context

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_context(
    ctx: dict = Depends(_get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Auth context + set RLS GUC on this request's DB session."""
    await set_tenant_guc(db, ctx["organisation_id"])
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
