from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.config import get_settings
from app.db import init_db
from app.middleware.rate_limit import RateLimitMiddleware

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Tests / local SQLite: create tables. Docker uses Alembic before uvicorn.
    await init_db()
    yield


app = FastAPI(
    title="GrantPilot AI API",
    version="0.4.0",
    description="Isolated multi-tenant backend. Not connected to CCAK.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.GRANTPILOT_CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Disable rate limits in pytest (GRANTPILOT_RATE_LIMIT=0)
_rl = os.getenv("GRANTPILOT_RATE_LIMIT", "1").lower() not in ("0", "false", "no")
app.add_middleware(RateLimitMiddleware, enabled=_rl)

app.include_router(api_router)
