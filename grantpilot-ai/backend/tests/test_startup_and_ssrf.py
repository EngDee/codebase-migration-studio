"""Production startup gate + SSRF allowlist validation."""
import pytest

from app.config import get_settings
from app.discovery.http_fetch import _is_blocked_ip, validate_public_https_url
from app.main import _should_create_schema_on_startup


def test_production_disables_create_all(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "production")
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "x" * 40)
    monkeypatch.setenv("GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "y" * 40)
    monkeypatch.setenv(
        "GRANTPILOT_DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db"
    )
    monkeypatch.setenv(
        "GRANTPILOT_WORKER_DATABASE_URL", "postgresql+asyncpg://w:p@localhost/db"
    )
    get_settings.cache_clear()
    assert _should_create_schema_on_startup() is False

    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    get_settings.cache_clear()
    assert _should_create_schema_on_startup() is True
    get_settings.cache_clear()


def test_skip_create_all_override(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    monkeypatch.setenv("GRANTPILOT_SKIP_CREATE_ALL", "true")
    get_settings.cache_clear()
    assert _should_create_schema_on_startup() is False
    monkeypatch.delenv("GRANTPILOT_SKIP_CREATE_ALL", raising=False)
    get_settings.cache_clear()


def test_production_requires_worker_database_url():
    from app.config import Settings

    with pytest.raises(ValueError, match="WORKER_DATABASE_URL"):
        Settings(
            GRANTPILOT_ENV="production",
            GRANTPILOT_JWT_SECRET="x" * 40,
            GRANTPILOT_SETTINGS_ENCRYPTION_KEY="y" * 40,
            GRANTPILOT_DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
            GRANTPILOT_WORKER_DATABASE_URL=None,
        )


def test_ssrf_blocks_metadata_and_loopback():
    assert validate_public_https_url("http://example.com/") == "scheme_not_https"
    assert validate_public_https_url("https://169.254.169.254/") is not None
    assert validate_public_https_url("https://127.0.0.1/") is not None
    assert validate_public_https_url("https://localhost/") is not None
    assert validate_public_https_url("https://metadata.google.internal/") is not None
    assert validate_public_https_url("https://metadata/") is not None


def test_ssrf_hostname_not_private_ip_when_dns_skipped():
    assert validate_public_https_url("https://api.grants.gov/v1/api/search2", check_dns=False) is None
    assert validate_public_https_url("https://www.afdb.org/en", check_dns=False) is None


def test_ssrf_private_literals_still_blocked():
    assert validate_public_https_url("https://10.0.0.1/", check_dns=False) == "private_ip_blocked"
    assert validate_public_https_url("https://192.168.1.1/", check_dns=False) == "private_ip_blocked"
    assert validate_public_https_url("https://172.16.0.1/", check_dns=False) == "private_ip_blocked"
    assert validate_public_https_url("https://[::1]/", check_dns=False) is not None
    assert validate_public_https_url("https://[fc00::1]/", check_dns=False) is not None
    assert validate_public_https_url("https://[fe80::1]/", check_dns=False) is not None


def test_ssrf_malformed_and_missing_host():
    assert validate_public_https_url("https:///", check_dns=False) is not None
    assert validate_public_https_url("not-a-url", check_dns=False) is not None


def test_blocked_ip_helpers():
    assert _is_blocked_ip("127.0.0.1") is True
    assert _is_blocked_ip("169.254.169.254") is True
    assert _is_blocked_ip("8.8.8.8") is False
    assert _is_blocked_ip("not-an-ip") is False
    assert _is_blocked_ip("::1") is True
