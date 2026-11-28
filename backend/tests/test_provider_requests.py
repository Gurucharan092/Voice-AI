"""Checks the exact requests sent to Groq and Gemini, without network access."""

import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.config import get_settings
from app.extract import extract_atmist

GOOD_JSON = json.dumps({"age": 48, "sex": "M", "vitals": {"sbp": 90, "dbp": 60, "hr": 118, "spo2": 94},
                        "treatments": [], "injuries_findings": [], "language_detected": "ta-en"})
TRANSCRIPT = "48 male chest pain BP 90 by 60 pulse 118 SpO2 94"


def _resp(url: str, payload: dict, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=payload, request=httpx.Request("POST", url))


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza_test_key")
    monkeypatch.setenv("GROQ_LLM_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("MOCK_AI_FALLBACK", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_groq_request_uses_json_mode_and_low_reasoning(keys):
    calls = []

    async def fake_post(self, url, **kw):
        calls.append((url, kw))
        return _resp(url, {"choices": [{"message": {"content": GOOD_JSON}}]})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist(TRANSCRIPT)

    url, kw = calls[0]
    assert "api.groq.com" in url
    assert kw["json"]["response_format"] == {"type": "json_object"}
    assert kw["json"]["reasoning_effort"] == "low"
    assert out.atmist.vitals.sbp == 90
    assert out.provider.startswith("groq:openai/gpt-oss-20b")


@pytest.mark.asyncio
async def test_groq_timeout_goes_straight_to_gemini_with_header_key(keys):
    calls = []

    async def fake_post(self, url, **kw):
        calls.append((url, kw))
        if "groq" in url:
            raise httpx.ReadTimeout("slow")
        return _resp(url, {"candidates": [{"content": {"parts": [{"text": GOOD_JSON}]}}]})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist(TRANSCRIPT)

    groq_calls = [c for c in calls if "groq" in c[0]]
    gemini_calls = [c for c in calls if "googleapis" in c[0]]
    assert len(groq_calls) == 1, "a timeout must not be retried on the same provider"
    assert len(gemini_calls) == 1
    url, kw = gemini_calls[0]
    assert "key=" not in url
    assert kw["headers"]["x-goog-api-key"] == "AIza_test_key"
    assert out.provider == "gemini-flash"


@pytest.mark.asyncio
async def test_malformed_json_is_retried_once_on_groq(keys):
    replies = iter(["not json", GOOD_JSON])

    async def fake_post(self, url, **kw):
        return _resp(url, {"choices": [{"message": {"content": next(replies)}}]})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist(TRANSCRIPT)
    assert out.provider.endswith("(attempt 2)")
