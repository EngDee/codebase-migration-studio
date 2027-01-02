"""Universal opportunity gate + demo mode."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services.opportunity_gate import demo_mode_enabled, evaluate_opportunity


def _opp(**kwargs):
    base = dict(
        verification_status="verified",
        record_type="open_call",
        status="active",
        deadline=None,
    )
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_demo_mode_default_false(monkeypatch):
    monkeypatch.delenv("GRANTPILOT_DEMO_MODE", raising=False)
    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    assert demo_mode_enabled() is False


def test_production_never_demo(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "production")
    monkeypatch.setenv("GRANTPILOT_DEMO_MODE", "true")
    assert demo_mode_enabled() is False


def test_sample_rejected_without_demo(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    monkeypatch.setenv("GRANTPILOT_DEMO_MODE", "false")
    r = evaluate_opportunity(_opp(verification_status="sample"))
    assert r.ok is False
    assert r.code == "sample_disabled"


def test_sample_allowed_in_demo_not_external(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    monkeypatch.setenv("GRANTPILOT_DEMO_MODE", "true")
    r = evaluate_opportunity(_opp(verification_status="sample"))
    assert r.ok is True
    r2 = evaluate_opportunity(_opp(verification_status="sample"), for_external_action=True)
    assert r2.ok is False
    assert r2.code == "sample_external_forbidden"


def test_unverified_rejected():
    r = evaluate_opportunity(_opp(verification_status="unverified"))
    assert r.ok is False


def test_portfolio_rejected():
    r = evaluate_opportunity(_opp(record_type="project_portfolio"))
    assert r.ok is False


def test_expired_rejected():
    past = datetime.now(timezone.utc) - timedelta(days=1)
    r = evaluate_opportunity(_opp(deadline=past))
    assert r.ok is False
    assert r.code == "expired"


def test_verified_open_call_ok():
    future = datetime.now(timezone.utc) + timedelta(days=30)
    r = evaluate_opportunity(_opp(deadline=future))
    assert r.ok is True
