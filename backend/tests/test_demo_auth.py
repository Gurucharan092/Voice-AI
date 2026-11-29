"""Demo sign-in: lets judges / local runs open EMT and ER without Supabase, and only then."""

import pytest
from fastapi import HTTPException

from app.config import get_settings
import app.main as main_module

REAL_AUTHENTICATE_TOKEN = main_module._authenticate_token


def _set_env(monkeypatch, **values):
    for key in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "DEMO_MODE"):
        monkeypatch.delenv(key, raising=False)
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_demo_tokens_work_when_supabase_is_not_configured(monkeypatch):
    _set_env(monkeypatch, SUPABASE_URL="", SUPABASE_ANON_KEY="")
    assert await REAL_AUTHENTICATE_TOKEN("demo-emt") == "emt"
    assert await REAL_AUTHENTICATE_TOKEN("demo-er") == "er"


@pytest.mark.asyncio
async def test_placeholder_supabase_values_count_as_not_configured(monkeypatch):
    _set_env(
        monkeypatch,
        SUPABASE_URL="https://your-project.supabase.co",
        SUPABASE_ANON_KEY="your-supabase-publishable-or-anon-key",
    )
    assert get_settings().demo_auth_enabled is True
    assert await REAL_AUTHENTICATE_TOKEN("demo-er") == "er"


@pytest.mark.asyncio
async def test_demo_never_grants_admin_or_accepts_other_tokens(monkeypatch):
    _set_env(monkeypatch, SUPABASE_URL="", SUPABASE_ANON_KEY="")
    for token in ("demo-admin", "anything"):
        with pytest.raises(HTTPException) as exc:
            await REAL_AUTHENTICATE_TOKEN(token)
        assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_demo_tokens_rejected_once_supabase_is_configured(monkeypatch):
    _set_env(monkeypatch, SUPABASE_URL="https://example.supabase.co", SUPABASE_ANON_KEY="anon-key")
    assert get_settings().demo_auth_enabled is False

    class FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, *args, **kwargs):
            class Response:
                status_code = 401
                is_error = True

            return Response()

    monkeypatch.setattr(main_module.httpx, "AsyncClient", FailingClient)
    with pytest.raises(HTTPException) as exc:
        await REAL_AUTHENTICATE_TOKEN("demo-emt")
    assert exc.value.status_code == 401


def test_demo_mode_can_be_forced_off(monkeypatch):
    _set_env(monkeypatch, SUPABASE_URL="", SUPABASE_ANON_KEY="", DEMO_MODE="off")
    assert get_settings().demo_auth_enabled is False
