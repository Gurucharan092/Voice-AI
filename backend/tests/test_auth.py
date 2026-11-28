import pytest
from fastapi import HTTPException

import app.main as main_module
from app.config import get_settings
from app.db import UserProfile, get_engine
from sqlmodel import Session
from uuid import UUID
from fastapi.testclient import TestClient

REAL_AUTHENTICATE_TOKEN = main_module._authenticate_token


class SupabaseResponse:
    def __init__(self, status_code: int, body: dict):
        self.status_code = status_code
        self.is_error = status_code >= 400
        self.body = body

    def json(self):
        return self.body


class SupabaseClient:
    def __init__(self, response: SupabaseResponse):
        self.response = response

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def get(self, *_args, **_kwargs):
        return self.response


@pytest.mark.asyncio
async def test_supabase_access_token_resolves_assigned_portal_role(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "public-test-key")
    user_id = UUID("6d4493be-a6e5-4c18-a004-a88dcfdad9e3")
    with Session(get_engine()) as session:
        session.add(UserProfile(
            user_id=user_id,
            email="emt@example.com",
            portal_role="emt",
            status="approved",
        ))
        session.commit()
    monkeypatch.setattr(
        main_module.httpx,
        "AsyncClient",
        lambda **_kwargs: SupabaseClient(SupabaseResponse(200, {"id": str(user_id), "email": "EMT@example.com"})),
    )
    get_settings.cache_clear()

    assert await REAL_AUTHENTICATE_TOKEN("test-access-token") == "emt"


@pytest.mark.asyncio
async def test_unassigned_email_is_denied(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "public-test-key")
    monkeypatch.setattr(
        main_module.httpx,
        "AsyncClient",
        lambda **_kwargs: SupabaseClient(
            SupabaseResponse(200, {"id": "6d4493be-a6e5-4c18-a004-a88dcfdad9e4", "email": "unknown@example.com"})
        ),
    )
    get_settings.cache_clear()

    with pytest.raises(HTTPException) as exc_info:
        await REAL_AUTHENTICATE_TOKEN("test-access-token")
    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_pending_er_profile_is_denied(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "public-test-key")
    user_id = UUID("6d4493be-a6e5-4c18-a004-a88dcfdad9e5")
    with Session(get_engine()) as session:
        session.add(UserProfile(
            user_id=user_id,
            email="er@example.com",
            portal_role="er",
            status="pending",
        ))
        session.commit()
    monkeypatch.setattr(
        main_module.httpx,
        "AsyncClient",
        lambda **_kwargs: SupabaseClient(SupabaseResponse(200, {"id": str(user_id), "email": "er@example.com"})),
    )
    get_settings.cache_clear()

    with pytest.raises(HTTPException) as exc_info:
        await REAL_AUTHENTICATE_TOKEN("test-access-token")
    assert exc_info.value.status_code == 403
    assert "pending administrator approval" in exc_info.value.detail


@pytest.mark.asyncio
async def test_admin_allowlist_grants_admin_role_without_profile(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "public-test-key")
    monkeypatch.setenv("ADMIN_USER_EMAILS", "admin@example.com")
    monkeypatch.setattr(
        main_module.httpx,
        "AsyncClient",
        lambda **_kwargs: SupabaseClient(
            SupabaseResponse(
                200,
                {"id": "6d4493be-a6e5-4c18-a004-a88dcfdad9e6", "email": "ADMIN@example.com",
                 "email_confirmed_at": "2026-11-29T00:00:00Z"},
            )
        ),
    )
    get_settings.cache_clear()

    assert await REAL_AUTHENTICATE_TOKEN("test-access-token") == "admin"


def test_admin_can_list_and_approve_pending_er_accounts():
    pending_id = UUID("6d4493be-a6e5-4c18-a004-a88dcfdad9e7")
    with Session(get_engine()) as session:
        session.add(UserProfile(
            user_id=pending_id,
            email="pending-er@example.com",
            portal_role="er",
            status="pending",
        ))
        session.commit()

    admin_headers = {"Authorization": "Bearer admin-test-token"}
    with TestClient(main_module.app) as client:
        pending = client.get("/api/admin/pending-er-users", headers=admin_headers)
        assert pending.status_code == 200
        assert any(user["user_id"] == str(pending_id) for user in pending.json())

        approved = client.post(f"/api/admin/users/{pending_id}/approve", headers=admin_headers)
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"
        assert client.get("/api/admin/pending-er-users", headers=admin_headers).json() == []


def test_non_admin_cannot_access_er_approval_routes():
    with TestClient(main_module.app) as client:
        assert client.get(
            "/api/admin/pending-er-users",
            headers={"Authorization": "Bearer er-test-token"},
        ).status_code == 403
