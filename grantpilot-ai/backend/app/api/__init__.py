"""HTTP routers for GrantPilot API v1."""
from fastapi import APIRouter

from app.api import (
    admin,
    agents,
    applications,
    auth,
    billing,
    communications,
    discovery,
    documents,
    health,
    matching,
    opportunities,
    profile,
    saved,
    verification,
)
from app.config import get_settings

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(profile.router)
api_router.include_router(opportunities.router)
api_router.include_router(matching.router)
api_router.include_router(saved.router)
api_router.include_router(documents.router)
api_router.include_router(discovery.router)
api_router.include_router(agents.router)
api_router.include_router(applications.router)
api_router.include_router(communications.router)
api_router.include_router(billing.router)
api_router.include_router(admin.router)
api_router.include_router(verification.router)

# Dev/seed router: registered only when Settings allow (never production).
# Endpoint itself also 404-gates so a mis-import cannot enable production seeds.
_settings = get_settings()
if _settings.dev_endpoints_enabled():
    from app.api import dev

    api_router.include_router(dev.router)
