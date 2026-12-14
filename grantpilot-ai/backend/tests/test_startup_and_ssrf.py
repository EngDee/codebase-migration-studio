"""Production startup gate + SSRF allowlist validation."""
import os

from app.discovery.http_fetch import validate_public_https_url
from app.main import _should_create_schema_on_startup


def test_production_disables_create_all(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "production")
    assert _should_create_schema_on_startup() is False
    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    assert _should_create_schema_on_startup() is True


def test_skip_create_all_override(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    monkeypatch.setenv("GRANTPILOT_SKIP_CREATE_ALL", "true")
    assert _should_create_schema_on_startup() is False
    monkeypatch.delenv("GRANTPILOT_SKIP_CREATE_ALL", raising=False)


def test_ssrf_blocks_metadata_and_loopback():
    assert validate_public_https_url("http://example.com/") == "scheme_not_https"
    assert validate_public_https_url("https://169.254.169.254/") is not None
    assert validate_public_https_url("https://127.0.0.1/") is not None
    assert validate_public_https_url("https://localhost/") is not None


def test_ssrf_hostname_not_treated_as_private_ip():
    """Regression: non-IP hostnames must not return private_ip_blocked."""
    # Without DNS, a normal hostname is acceptable (mock transport path).
    assert validate_public_https_url("https://api.grants.gov/v1/api/search2", check_dns=False) is None
    assert validate_public_https_url("https://www.afdb.org/en", check_dns=False) is None
    # Literal private IPs remain blocked regardless of check_dns.
    assert validate_public_https_url("https://10.0.0.5/", check_dns=False) == "private_ip_blocked"
    assert validate_public_https_url("https://192.168.1.1/", check_dns=False) == "private_ip_blocked"
