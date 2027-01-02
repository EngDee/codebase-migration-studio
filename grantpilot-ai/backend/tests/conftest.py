"""Shared pytest fixtures for GrantPilot backend tests.

Critical: never call reload_settings() during fixture teardown while
monkeypatch still holds patched env vars. Fixture teardown order is LIFO
relative to dependents; monkeypatch restores *after* most autouse fixtures.
Calling get_settings() while GRANTPILOT_ENV=production (or scan enabled)
was still patched leaked fail-closed policy into subsequent tests.
"""
from __future__ import annotations

import pytest

from app.config import get_settings
from app import storage as storage_service


@pytest.fixture(autouse=True)
def _clear_settings_cache_between_tests():
    """Drop cached Settings so the next access rebuilds from restored env."""
    yield
    get_settings.cache_clear()
    storage_service.get_backend.cache_clear()
