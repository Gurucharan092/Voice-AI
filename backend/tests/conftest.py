"""Pytest fixtures providing an isolated temporary database for each test session."""

import sys
from pathlib import Path
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import app.db as db_module
from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_goldenhour.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    get_settings.cache_clear()
    db_module._engine = None
    db_module.init_db()
    yield
    if db_module._engine is not None:
        db_module._engine.dispose()
        db_module._engine = None
    get_settings.cache_clear()

