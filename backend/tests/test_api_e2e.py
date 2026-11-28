"""End-to-end API and WebSocket tests using FastAPI TestClient."""

from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

from app.asr import ASRResult
from app.extract import ExtractionOutcome
from app.main import app
from app.schema import ATMIST, Vitals

EMT_AUTH = {"Authorization": "Bearer emt-test-token"}
ER_AUTH = {"Authorization": "Bearer er-test-token"}


def test_full_handover_answer_update_bay_ready_and_sms_flow():
    initial_asr = ASRResult(
        transcript="48-year-old male, severe chest pain 30 minutes-aa irukku, heavy sweating, BP 90 by 60, pulse 118, SpO2 94, aspirin kuduthutom, 7 minutes-la vandhuduvom.",
        provider="test-asr",
        language="ta-en",
    )
    initial_ext = ExtractionOutcome(
        atmist=ATMIST(
            age=48,
            sex="M",
            time_of_onset_min=30,
            mechanism_or_complaint="chest pain",
            injuries_findings=["heavy sweating"],
            vitals=Vitals(sbp=90, dbp=60, hr=118, spo2=94),
            treatments=["aspirin"],
            eta_min=7,
            language_detected="ta-en",
        ),
        raw_llm_output="{}",
        provider="test-llm",
        flags=[],
        normalized_transcript=initial_asr.transcript,
    )

    answer_asr = ASRResult(transcript="Patient is alert", provider="test-asr", language="en")
    answer_ext = ExtractionOutcome(
        atmist=ATMIST(vitals=Vitals(avpu="A")),
        raw_llm_output="{}",
        provider="test-llm",
        flags=[],
        normalized_transcript=answer_asr.transcript,
    )

    update_asr = ASRResult(transcript="BP dropped to 78 by 50, starting saline", provider="test-asr", language="en")
    update_ext = ExtractionOutcome(
        atmist=ATMIST(vitals=Vitals(sbp=78, dbp=50), treatments=["IV saline"]),
        raw_llm_output="{}",
        provider="test-llm",
        flags=[],
        normalized_transcript=update_asr.transcript,
    )

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

        with client.websocket_connect("/ws/er", subprotocols=["bearer", "er-test-token"]) as ws_er:
            with (
                patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=initial_asr)),
                patch("app.pipeline.extract_atmist", new=AsyncMock(return_value=initial_ext)),
            ):
                resp = client.post(
                    "/api/handover",
                    files={"audio": ("handover.webm", b"fake-audio-bytes", "audio/webm")},
                    headers=EMT_AUTH,
                )
            assert resp.status_code == 200
            data = resp.json()
            case_id = data["case"]["id"]
            assert data["case"]["scoring"]["esi"]["level"] == 1
            assert data["followup"]["question_id"] == "ask_avpu"

            er_msg = ws_er.receive_json()
            assert er_msg["event"] == "case.created"
            assert er_msg["data"]["id"] == case_id

            # Answer follow-up
            with (
                patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=answer_asr)),
                patch("app.pipeline.extract_atmist", new=AsyncMock(return_value=answer_ext)),
            ):
                ans_resp = client.post(
                    f"/api/handover/{case_id}/answer",
                    files={"audio": ("ans.webm", b"fake-audio-bytes", "audio/webm")},
                    data={"question_id": "ask_avpu"},
                    headers=EMT_AUTH,
                )
            assert ans_resp.status_code == 200
            ans_case = ans_resp.json()["case"]
            assert ans_case["atmist"]["vitals"]["avpu"] == "A"
            assert ans_case["followup"]["question_id"] == "ask_rr"
            assert ws_er.receive_json()["event"] == "case.updated"

            # En-route update
            with (
                patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=update_asr)),
                patch("app.pipeline.extract_atmist", new=AsyncMock(return_value=update_ext)),
            ):
                upd_resp = client.post(
                    f"/api/handover/{case_id}/update",
                    files={"audio": ("upd.webm", b"fake-audio-bytes", "audio/webm")},
                    headers=EMT_AUTH,
                )
            assert upd_resp.status_code == 200
            upd_case = upd_resp.json()["case"]
            assert upd_case["atmist"]["vitals"]["sbp"] == 78
            assert "IV saline" in upd_case["atmist"]["treatments"]
            assert len(upd_case["timeline"]) == 3
            assert ws_er.receive_json()["event"] == "vitals.appended"

            # Bay ready push to EMT
            with client.websocket_connect(
                f"/ws/emt/{case_id}",
                subprotocols=["bearer", "emt-test-token"],
            ) as ws_emt:
                bay_resp = client.post(
                    f"/api/cases/{case_id}/bay-ready",
                    json={"bay_number": "2"},
                    headers=ER_AUTH,
                )
                assert bay_resp.status_code == 200
                emt_msg = ws_emt.receive_json()
                assert emt_msg["event"] == "bay.ready"
                assert emt_msg["data"]["bay_number"] == "2"

        # 2G SMS ingest
        sms_resp = client.post(
            "/api/sms/ingest",
            json={"packet": "GH1|M48|CHEST_PAIN_30M|BP90/60|HR118|SPO94|ASPIRIN|ESI1|ETA7M"},
            headers=ER_AUTH,
        )
        assert sms_resp.status_code == 200
        assert sms_resp.json()["case"]["via_sms"] is True

        # Reload all cases
        cases_resp = client.get("/api/cases", headers=ER_AUTH)
        assert cases_resp.status_code == 200
        assert len(cases_resp.json()) >= 2


def test_api_requires_auth_and_restricts_portal_roles():
    with TestClient(app) as client:
        assert client.get("/api/cases").status_code == 401
        assert client.get("/api/me", headers=EMT_AUTH).json() == {"role": "emt"}
        assert client.get("/api/cases", headers=EMT_AUTH).status_code == 403
        assert client.get("/api/cases", headers=ER_AUTH).status_code == 200
        preflight = client.options(
            "/api/me",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == "http://localhost:5173"
