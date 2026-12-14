"""Production startup gate + SSRF allowlist validation."""
import os

import pytest

from app.discovery.http_fetch import validate_public_https_url
from app.main import _should_create_schema_on_startup


def test_production_disables_create_all(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "production")
    # Clear settings cache if present
    from app.config import get_settings

    get_settings.cache_clear()
    assert _should_create_schema_on_startup() is False
    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    get_settings.cache_clear()


def test_skip_create_all_override(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    monkeypatch.setenv("GRANTPILOT_SKIP_CREATE_ALL", "true")
    from app.config import get_settings

    get_settings.cache_clear()
    assert _should_create_schema_on_startup() is False
    monkeypatch.delenv("GRANTPILOT_SKIP_CREATE_ALL", raising=False)
    get_settings.cache_clear()


def test_ssrf_blocks_metadata_and_loopback():
    assert validate_public_https_url("http://example.com/") == "scheme_not_https"
    assert validate_public_https_url("https://169.254.169.254/") is not None
    assert validate_public_https_url("https://127.0.0.1/") is not None
    assert validate_public_https_url("https://localhost/") is not None
