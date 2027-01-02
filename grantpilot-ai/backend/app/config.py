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

_DEV_ENDPOINT_ENVS = frozenset({"development", "test", "dev"})


class Settings(BaseSettings):
    GRANTPILOT_ENV: str = ""
    GRANTPILOT_E2E_SEED: bool = False
    # Legacy name retained for encrypted settings derivation fallback in dev only.
    GRANTPILOT_JWT_SECRET: str = "dev-only-change-me"
    GRANTPILOT_SETTINGS_ENCRYPTION_KEY: str | None = None
    GRANTPILOT_DATABASE_URL: str = "sqlite+aiosqlite:///:memory:"
    GRANTPILOT_WORKER_DATABASE_URL: str | None = None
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
    GRANTPILOT_PLATFORM_ADMIN_EMAILS: str = ""

    GRANTPILOT_LLM_ENABLED: bool = False
    GRANTPILOT_LLM_API_KEY: str | None = None
    GRANTPILOT_LLM_BASE_URL: str | None = None
    GRANTPILOT_LLM_MODEL: str = "gpt-4o-mini"

    # S1-03: upload malware quarantine. OFF by default — when ON, uploads start
    # as pending_scan and stay fail-closed until a genuine scan result is applied.
    # Never interpret "scanner disabled" as "file is clean".
    GRANTPILOT_UPLOAD_SCAN_ENABLED: bool = False

    # Session policy (opaque HttpOnly cookies)
    SESSION_IDLE_MINUTES: int = 30
    SESSION_ABSOLUTE_MINUTES: int = 12 * 60
    SESSION_COOKIE_NAME_DEV: str = "grantpilot_session"
    # Force Secure cookie even outside production (e.g. HTTPS staging)
    SESSION_COOKIE_SECURE: bool = False

    # Deprecated: JWT no longer used for browser auth; kept for fail-closed secret checks
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    class Config:
        env_file = ".env"
        case_sensitive = True

    def normalized_env(self) -> str:
        return (self.GRANTPILOT_ENV or "").strip().lower()

    def trusted_origins(self) -> list[str]:
        return [o.strip() for o in self.GRANTPILOT_CORS_ORIGINS.split(",") if o.strip()]

    @model_validator(mode="after")
    def fail_closed_in_production(self):
        env = self.normalized_env()
        if env == "production":
            if self.GRANTPILOT_JWT_SECRET in _INSECURE_JWT_DEFAULTS or len(self.GRANTPILOT_JWT_SECRET) < 32:
                raise ValueError(
                    "Production requires GRANTPILOT_JWT_SECRET (>=32 chars, not a default value) "
                    "as general app secret material"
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
            object.__setattr__(self, "GRANTPILOT_E2E_SEED", False)
            object.__setattr__(self, "SESSION_COOKIE_SECURE", True)
        return self

    def is_dev_like(self) -> bool:
        return self.normalized_env() in _DEV_ENDPOINT_ENVS

    def dev_endpoints_enabled(self) -> bool:
        env = self.normalized_env()
        if env == "production":
            return False
        if env in _DEV_ENDPOINT_ENVS:
            return True
        if env == "staging":
            return bool(self.GRANTPILOT_E2E_SEED)
        return False

    def worker_database_url(self) -> str:
        explicit = (self.GRANTPILOT_WORKER_DATABASE_URL or "").strip()
        if explicit:
            return explicit
        if self.normalized_env() == "production":
            raise RuntimeError(
                "GRANTPILOT_WORKER_DATABASE_URL is required in production for outbox workers"
            )
        return self.GRANTPILOT_DATABASE_URL

    def settings_encryption_material(self) -> str:
        if self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY:
            return self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY
        if self.is_dev_like():
            return f"dev-fallback::{self.GRANTPILOT_JWT_SECRET}"
        raise RuntimeError("GRANTPILOT_SETTINGS_ENCRYPTION_KEY is required")


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()
