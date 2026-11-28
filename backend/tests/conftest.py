"""Pytest fixtures providing an isolated temporary database for each test session."""

import sys
from pathlib import Path
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import app.db as db_module
from app.config import get_settings
import app.main as main_module


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_goldenhour.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    get_settings.cache_clear()
    db_module._engine = None
    db_module.init_db()

    async def authenticate_test_token(token: str) -> str:
        roles = {"emt-test-token": "emt", "er-test-token": "er", "admin-test-token": "admin"}
        if token not in roles:
            from fastapi import HTTPException
            raise HTTPException(status_code=401, detail="Invalid test token")
        return roles[token]

    monkeypatch.setattr(main_module, "_authenticate_token", authenticate_test_token)
    yield
    if db_module._engine is not None:
        db_module._engine.dispose()
        db_module._engine = None
    get_settings.cache_clear()
