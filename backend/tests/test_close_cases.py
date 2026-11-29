"""ER board: remove selected cases or clear the board. Cases are closed, never deleted."""

from fastapi.testclient import TestClient
from sqlmodel import Session, select

import app.db as db_module
from app.main import app

EMT_AUTH = {"Authorization": "Bearer emt-test-token"}
ER_AUTH = {"Authorization": "Bearer er-test-token"}


def _new_case(client: TestClient, transcript: str) -> str:
    resp = client.post("/api/handover/text", json={"transcript": transcript}, headers=EMT_AUTH)
    assert resp.status_code == 200, resp.text
    return resp.json()["case"]["id"]


def _board(client: TestClient) -> list[str]:
    return [c["id"] for c in client.get("/api/cases", headers=ER_AUTH).json()]


def test_remove_selected_cases_and_clear_board(monkeypatch):
    monkeypatch.setenv("MOCK_AI_FALLBACK", "true")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from app.config import get_settings
    get_settings.cache_clear()

    with TestClient(app) as client:
        a = _new_case(client, "58 male chest pain BP 90/60 pulse 120 ETA 10 minutes")
        b = _new_case(client, "70 female stroke BP 180/100 pulse 88 ETA 8 minutes")
        c = _new_case(client, "25 male fracture fall from bike pulse 100 ETA 5 minutes")
        assert set(_board(client)) == {a, b, c}

        with client.websocket_connect("/ws/er", subprotocols=["bearer", "er-test-token"]) as ws:
            resp = client.post("/api/cases/close", json={"case_ids": [a, b, "GH-UNKNOWN"]}, headers=ER_AUTH)
            assert resp.status_code == 200
            assert resp.json() == {"closed": [a, b]}
            assert ws.receive_json() == {"event": "cases.removed", "data": {"case_ids": [a, b]}}

        assert _board(client) == [c]

        # Closing again is a no-op
        assert client.post("/api/cases/close", json={"case_ids": [a]}, headers=ER_AUTH).json() == {"closed": []}

        # Clear board
        assert client.post("/api/cases/close", json={"all": True}, headers=ER_AUTH).json() == {"closed": [c]}
        assert _board(client) == []

        # Closed cases are kept for the record, with an audit entry each
        assert len(db_module.list_cases(include_closed=True)) == 3
        with Session(db_module.get_engine()) as session:
            closed_logs = session.exec(
                select(db_module.AuditRow).where(db_module.AuditRow.event_type == "case.closed")
            ).all()
        assert sorted(r.case_id for r in closed_logs) == sorted([a, b, c])

        # A closed case is still readable by id (e.g. by the EMT phone that sent it)
        assert client.get(f"/api/cases/{a}", headers=EMT_AUTH).json()["status"] == "closed"
    get_settings.cache_clear()


def test_only_er_can_close_cases():
    with TestClient(app) as client:
        resp = client.post("/api/cases/close", json={"all": True}, headers=EMT_AUTH)
        assert resp.status_code == 403
        resp = client.post("/api/cases/close", json={"all": True})
        assert resp.status_code == 401
