"""Admin surfaces — health only in this slice (no secret values returned)."""
from fastapi import APIRouter, Header, HTTPException

from app.billing.health import payment_methods_health
from app.config import get_settings
from app.deps import CurrentContext

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/payment-methods/health")
async def admin_payment_health(
    ctx: CurrentContext,
    x_admin_key: str | None = Header(default=None),
):
    """Founders with membership can view; optional admin key when configured."""
    settings = get_settings()
    if settings.GRANTPILOT_ADMIN_API_KEY:
        if x_admin_key != settings.GRANTPILOT_ADMIN_API_KEY:
            # Still allow authenticated org members for self-serve status
            if ctx.get("role") not in ("founder", "admin"):
                raise HTTPException(status_code=403, detail="Admin key or founder role required")
    return payment_methods_health()
