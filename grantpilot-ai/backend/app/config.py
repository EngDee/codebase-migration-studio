from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings

_INSECURE_JWT_DEFAULTS = frozenset(
    {
        "dev-only-change-me",
        "change-me",
        "secret",
        "jwt-secret",
    }
)

# Only these values may enable development endpoints without an extra seed flag.
_DEV_ENDPOINT_ENVS = frozenset({"development", "test", "dev"})


class Settings(BaseSettings):
    # Empty default is intentional: missing/malformed env must NOT enable dev routes.
    # Explicitly set GRANTPILOT_ENV=development|test for local work and CI.
    GRANTPILOT_ENV: str = ""
    # Explicit opt-in for E2E seed endpoints outside development/test (never production).
    GRANTPILOT_E2E_SEED: bool = False
    GRANTPILOT_JWT_SECRET: str = "dev-only-change-me"
    # Separate from JWT — used to encrypt Admin CMS secrets at rest
    GRANTPILOT_SETTINGS_ENCRYPTION_KEY: str | None = None
    GRANTPILOT_DATABASE_URL: str = "sqlite+aiosqlite:///:memory:"
    # Celery outbox workers must use a NOSUPERUSER/NOBYPASSRLS role (grantpilot_worker).
    # Required in production; dev/test may omit and fall back to GRANTPILOT_DATABASE_URL.
    GRANTPILOT_WORKER_DATABASE_URL: str | None = None
    # Include both localhost and 127.0.0.1 — browsers treat them as distinct origins.
    GRANTPILOT_CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173"
    )
    GRANTPILOT_STORAGE_ROOT: str = "./storage_data"
    GRANTPILOT_STORAGE_BACKEND: str = "local"
    GRANTPILOT_S3_ENDPOINT: str | None = None
    GRANTPILOT_S3_ACCESS_KEY: str | None = None
    GRANTPILOT_S3_SECRET_KEY: str | None = None
    GRANTPILOT_S3_BUCKET: str = "grantpilot-docs"
    GRANTPILOT_S3_REGION: str = "us-east-1"
    GRANTPILOT_REDIS_URL: str = "redis://localhost:6379/0"
    GRANTPILOT_SMTP_HOST: str = "localhost"
    GRANTPILOT_SMTP_PORT: int = 1025
    GRANTPILOT_SMTP_FROM: str = "noreply@grantpilot.local"
    GRANTPILOT_SMTP_USERNAME: str | None = None
    GRANTPILOT_SMTP_PASSWORD: str | None = None
    GRANTPILOT_SMTP_USE_TLS: bool = False
    GRANTPILOT_SMTP_DRY_RUN: bool = True

    GRANTPILOT_BILLING_DRY_RUN: bool = True
    STRIPE_SECRET_KEY: str | None = None
    STRIPE_WEBHOOK_SECRET: str | None = None
    STRIPE_PUBLISHABLE_KEY: str | None = None
    DARAJA_CONSUMER_KEY: str | None = None
    DARAJA_CONSUMER_SECRET: str | None = None
    DARAJA_SHORTCODE: str | None = None
    DARAJA_PASSKEY: str | None = None
    DARAJA_CALLBACK_URL: str | None = None
    DARAJA_ENV: str = "sandbox"
    PESAPAL_CONSUMER_KEY: str | None = None
    PESAPAL_CONSUMER_SECRET: str | None = None
    PESAPAL_IPN_ID: str | None = None
    PESAPAL_ENV: str = "sandbox"
    # Comma-separated emails bootstrapped as platform admins (optional)
    GRANTPILOT_PLATFORM_ADMIN_EMAILS: str = ""

    GRANTPILOT_LLM_ENABLED: bool = False
    GRANTPILOT_LLM_API_KEY: str | None = None
    GRANTPILOT_LLM_BASE_URL: str | None = None
    GRANTPILOT_LLM_MODEL: str = "gpt-4o-mini"

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    class Config:
        env_file = ".env"
        case_sensitive = True

    def normalized_env(self) -> str:
        return (self.GRANTPILOT_ENV or "").strip().lower()

    @model_validator(mode="after")
    def fail_closed_in_production(self):
        env = self.normalized_env()
        if env == "production":
            if self.GRANTPILOT_JWT_SECRET in _INSECURE_JWT_DEFAULTS or len(self.GRANTPILOT_JWT_SECRET) < 32:
                raise ValueError(
                    "Production requires GRANTPILOT_JWT_SECRET (>=32 chars, not a default value)"
                )
            if not self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY or len(self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY) < 32:
                raise ValueError(
                    "Production requires GRANTPILOT_SETTINGS_ENCRYPTION_KEY (>=32 chars), separate from JWT"
                )
            if not (self.GRANTPILOT_WORKER_DATABASE_URL or "").strip():
                raise ValueError(
                    "Production requires GRANTPILOT_WORKER_DATABASE_URL "
                    "(NOSUPERUSER/NOBYPASSRLS grantpilot_worker role DSN)"
                )
            # Never allow E2E seed in production even if mis-set in env files.
            object.__setattr__(self, "GRANTPILOT_E2E_SEED", False)
        return self

    def is_dev_like(self) -> bool:
        return self.normalized_env() in _DEV_ENDPOINT_ENVS

    def dev_endpoints_enabled(self) -> bool:
        """Development/seed endpoints — fail closed unless explicitly allowed.

        - production: always False (E2E seed forced off by validator)
        - development | test | dev: True
        - staging: only when GRANTPILOT_E2E_SEED is True
        - empty / unknown / malformed: False
        """
        env = self.normalized_env()
        if env == "production":
            return False
        if env in _DEV_ENDPOINT_ENVS:
            return True
        if env == "staging":
            return bool(self.GRANTPILOT_E2E_SEED)
        return False

    def worker_database_url(self) -> str:
        """DSN for outbox Celery workers.

        Production: must be GRANTPILOT_WORKER_DATABASE_URL (validated above).
        Dev/test: fall back to GRANTPILOT_DATABASE_URL (e.g. SQLite in-memory).
        """
        explicit = (self.GRANTPILOT_WORKER_DATABASE_URL or "").strip()
        if explicit:
            return explicit
        if self.normalized_env() == "production":
            raise RuntimeError(
                "GRANTPILOT_WORKER_DATABASE_URL is required in production for outbox workers"
            )
        return self.GRANTPILOT_DATABASE_URL

    def settings_encryption_material(self) -> str:
        """Material for Fernet key derivation — never reuse JWT secret in production path."""
        if self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY:
            return self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY
        if self.is_dev_like():
            return f"dev-fallback::{self.GRANTPILOT_JWT_SECRET}"
        raise RuntimeError("GRANTPILOT_SETTINGS_ENCRYPTION_KEY is required")


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    """Clear cache and reload Settings (tests / process env changes)."""
    get_settings.cache_clear()
    return get_settings()
