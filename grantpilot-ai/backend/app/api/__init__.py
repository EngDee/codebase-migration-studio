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


def create_api_router() -> APIRouter:
    """Build the v1 API router from current Settings.

    Dev/seed routes are included only when Settings allow them. Production
    startup never registers those paths; a runtime gate inside the handler is
    defense-in-depth only.
    """
    router = APIRouter()
    router.include_router(health.router)
    router.include_router(auth.router)
    router.include_router(profile.router)
    router.include_router(opportunities.router)
    router.include_router(matching.router)
    router.include_router(saved.router)
    router.include_router(documents.router)
    router.include_router(discovery.router)
    router.include_router(agents.router)
    router.include_router(applications.router)
    router.include_router(communications.router)
    router.include_router(billing.router)
    router.include_router(admin.router)
    router.include_router(verification.router)

    settings = get_settings()
    if settings.dev_endpoints_enabled():
        from app.api import dev

        router.include_router(dev.router)
    return router


# Default process-level router (created once at import for uvicorn `app.main:app`).
api_router = create_api_router()
