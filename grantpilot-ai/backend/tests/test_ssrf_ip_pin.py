"""SSRF IP-pin / DNS rebinding oriented unit tests."""
from app.discovery.http_fetch import (
    _first_public_ip,
    _is_blocked_ip,
    validate_public_https_url,
)


def test_first_public_ip_rejects_all_private(monkeypatch):
    monkeypatch.setattr(
        "app.discovery.http_fetch.resolve_host_ips",
        lambda host: ["10.0.0.5", "192.168.1.2"],
    )
    assert _first_public_ip("evil.example") is None


def test_first_public_ip_accepts_public(monkeypatch):
    monkeypatch.setattr(
        "app.discovery.http_fetch.resolve_host_ips",
        lambda host: ["8.8.8.8"],
    )
    assert _first_public_ip("dns.google") == "8.8.8.8"


def test_rebinding_mixed_answers_blocked_by_validate(monkeypatch):
    # Any private answer causes host to be treated as blocked
    monkeypatch.setattr(
        "app.discovery.http_fetch.resolve_host_ips",
        lambda host: ["8.8.8.8", "169.254.169.254"],
    )
    assert validate_public_https_url("https://mixed.example/", check_dns=True) == (
        "resolved_private_or_blocked"
    )


def test_metadata_literals():
    assert _is_blocked_ip("169.254.169.254") is True
    assert validate_public_https_url("https://169.254.169.254/") is not None
