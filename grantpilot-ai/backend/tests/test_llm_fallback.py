"""LLM path: real invocation boundary with mocked provider failures and observability."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.agents.schemas import OpportunitySnapshot, ProfileSnapshot
from app.services import model_service
from app.services.model_service import generate_proposal, llm_configured


PROFILE = ProfileSnapshot(
    company_name="Acme Coop",
    country="Kenya",
    sector="Climate",
    summary="Adaptation work.",
)
OPP = OpportunitySnapshot(
    id="opp-llm-1",
    title="Climate Grant",
    funder="Example",
    opportunity_type="grant",
    summary="Support climate adaptation.",
    verification_status="verified",
    countries="KE",
    sectors="Climate",
)


@pytest.fixture
def enable_llm(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_LLM_ENABLED", "true")
    monkeypatch.setenv("GRANTPILOT_LLM_API_KEY", "test-key-not-real")
    monkeypatch.setenv("GRANTPILOT_LLM_BASE_URL", "https://llm.example.test/v1")
    monkeypatch.setenv("GRANTPILOT_LLM_MODEL", "gpt-4o-mini")
    # Clear settings cache if present
    try:
        from app.config import get_settings

        get_settings.cache_clear()
    except Exception:
        pass
    yield
    try:
        from app.config import get_settings

        get_settings.cache_clear()
    except Exception:
        pass


def test_llm_configured_true_when_enabled(enable_llm):
    assert llm_configured() is True


@pytest.mark.asyncio
async def test_timeout_falls_back_with_reason(enable_llm):
    with patch("app.services.model_service.httpx.AsyncClient") as client_cls:
        instance = AsyncMock()
        instance.__aenter__.return_value = instance
        instance.__aexit__.return_value = None
        instance.post = AsyncMock(side_effect=httpx.TimeoutException("timed out"))
        client_cls.return_value = instance

        draft = await generate_proposal(PROFILE, OPP, [], confirmed_facts=None)
        assert draft.mode == "deterministic_fallback"
        assert draft.generation_meta is not None
        assert draft.generation_meta.fallback_reason == "timeout"
        assert draft.generation_meta.provider_host == "llm.example.test"
        assert draft.generation_meta.model == "gpt-4o-mini"


@pytest.mark.asyncio
async def test_rate_limit_falls_back(enable_llm):
    resp = MagicMock()
    resp.status_code = 429
    resp.json.return_value = {"error": "rate limited"}

    with patch("app.services.model_service.httpx.AsyncClient") as client_cls:
        instance = AsyncMock()
        instance.__aenter__.return_value = instance
        instance.__aexit__.return_value = None
        instance.post = AsyncMock(return_value=resp)
        client_cls.return_value = instance

        draft = await generate_proposal(PROFILE, OPP, [])
        assert draft.mode == "deterministic_fallback"
        assert draft.generation_meta.fallback_reason == "rate_limited"
        assert draft.generation_meta.http_status == 429


@pytest.mark.asyncio
async def test_provider_outage_falls_back(enable_llm):
    resp = MagicMock()
    resp.status_code = 503

    with patch("app.services.model_service.httpx.AsyncClient") as client_cls:
        instance = AsyncMock()
        instance.__aenter__.return_value = instance
        instance.__aexit__.return_value = None
        instance.post = AsyncMock(return_value=resp)
        client_cls.return_value = instance

        draft = await generate_proposal(PROFILE, OPP, [])
        assert draft.mode == "deterministic_fallback"
        assert draft.generation_meta.fallback_reason == "provider_outage:503"


@pytest.mark.asyncio
async def test_malformed_response_falls_back(enable_llm):
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "choices": [{"message": {"content": "not-json{{{{"}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }

    with patch("app.services.model_service.httpx.AsyncClient") as client_cls:
        instance = AsyncMock()
        instance.__aenter__.return_value = instance
        instance.__aexit__.return_value = None
        instance.post = AsyncMock(return_value=resp)
        client_cls.return_value = instance

        draft = await generate_proposal(PROFILE, OPP, [])
        assert draft.mode == "deterministic_fallback"
        assert draft.generation_meta.fallback_reason == "malformed_response"
        assert draft.generation_meta.total_tokens == 15


@pytest.mark.asyncio
async def test_successful_llm_path_records_usage(enable_llm):
    payload = {
        "title": "LLM Draft",
        "sections": [
            {
                "heading": "Concept note",
                "body": "Acme Coop seeks support under Climate Grant.",
                "sources_used": ["profile", "opportunity"],
                "gaps": [],
            }
        ],
        "gaps_summary": ["Budget not invented"],
    }
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "choices": [{"message": {"content": json.dumps(payload)}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140},
    }

    with patch("app.services.model_service.httpx.AsyncClient") as client_cls:
        instance = AsyncMock()
        instance.__aenter__.return_value = instance
        instance.__aexit__.return_value = None
        instance.post = AsyncMock(return_value=resp)
        client_cls.return_value = instance

        draft = await generate_proposal(PROFILE, OPP, [])
        assert draft.mode == "llm"
        assert draft.title == "LLM Draft"
        assert draft.generation_meta is not None
        assert draft.generation_meta.fallback_reason is None
        assert draft.generation_meta.total_tokens == 140
        assert draft.generation_meta.provider_host == "llm.example.test"
        assert draft.generation_meta.estimated_cost_usd is not None
        assert draft.generation_meta.latency_ms is not None


@pytest.mark.asyncio
async def test_request_does_not_embed_api_key_in_logs(enable_llm, caplog):
    import logging

    resp = MagicMock()
    resp.status_code = 500

    with patch("app.services.model_service.httpx.AsyncClient") as client_cls:
        instance = AsyncMock()
        instance.__aenter__.return_value = instance
        instance.__aexit__.return_value = None
        instance.post = AsyncMock(return_value=resp)
        client_cls.return_value = instance

        with caplog.at_level(logging.WARNING, logger="grantpilot.model_service"):
            await generate_proposal(PROFILE, OPP, [])

    joined = " ".join(r.message for r in caplog.records)
    assert "test-key-not-real" not in joined
    assert "Bearer" not in joined
