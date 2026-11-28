"""Spoken vitals read-back: what is read, how replies are understood, and the API round trip."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.asr import ASRResult
from app.extract import ExtractionOutcome
from app.main import app
from app.readback import build_readback, changed_readback_fields, classify_reply
from app.schema import ATMIST, Vitals

SAMPLE = ATMIST(age=48, sex="M", vitals=Vitals(sbp=90, dbp=60, hr=118, spo2=94), eta_min=7,
                language_detected="ta-en", mechanism_or_complaint="chest pain")
EMT_AUTH = {"Authorization": "Bearer emt-test-token"}


def test_readback_text_and_language():
    rb = build_readback(SAMPLE)
    assert rb.text == "Heard: 48 year male, BP 90 over 60, Pulse 118, S P O 2 94, arriving in 7 minutes."
    assert [i.field for i in rb.items] == ["patient", "bp", "hr", "spo2", "eta_min"]
    assert rb.language == "ta"
    assert "சரி" in rb.prompt_text
    assert rb.prompt_text_en.startswith("Is that correct?")


def test_no_readback_without_vitals():
    assert build_readback(ATMIST(age=60, sex="F", eta_min=5)) is None


def test_update_readback_only_changed_fields():
    rb = build_readback(SAMPLE, only=changed_readback_fields({"vitals.sbp": 78, "vitals.dbp": 50, "treatments": ["IV saline"]}),
                        prefix="Heard update")
    assert rb.text == "Heard update: BP 90 over 60."


@pytest.mark.parametrize("reply, kind", [
    ("Correct", "confirm"), ("yes, all correct", "confirm"), ("sari", "confirm"), ("ஆமா சரி", "confirm"),
    ("haan sahi hai", "confirm"), ("हाँ", "confirm"), ("theek hai", "confirm"),
    ("no, pulse 128", "correction"), ("illa, BP 122 by 78", "correction"), ("age 52", "correction"),
    ("correct, but pulse 108", "correction"),
    ("no", "deny"), ("illa", "deny"), ("galat", "deny"),
    ("", "unclear"), ("hmm", "unclear"),
])
def test_classify_reply(reply, kind):
    assert classify_reply(reply) == kind


def _ext(atmist: ATMIST, text: str) -> ExtractionOutcome:
    return ExtractionOutcome(atmist=atmist, raw_llm_output="{}", provider="test-llm", flags=[], normalized_transcript=text)


def test_readback_round_trip_confirm_and_correct():
    with TestClient(app) as client:
        with patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=ASRResult("x", "test-asr"))), \
             patch("app.pipeline.extract_atmist", new=AsyncMock(return_value=_ext(SAMPLE, "x"))):
            r = client.post("/api/handover", files={"audio": ("a.webm", b"123", "audio/webm")}, headers=EMT_AUTH)
        case = r.json()["case"]
        assert case["readback"]["text"].startswith("Heard: 48 year male, BP 90 over 60")
        assert case["vitals_confirmed"] is False

        # "correct" -> confirmed, and no extraction call is made
        extract = AsyncMock()
        with patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=ASRResult("correct", "test-asr"))), \
             patch("app.pipeline.extract_atmist", new=extract):
            r = client.post(f"/api/handover/{case['id']}/confirm", files={"audio": ("a.webm", b"1", "audio/webm")}, headers=EMT_AUTH)
        body = r.json()
        assert body["case"]["vitals_confirmed"] is True
        assert body["case"]["vitals_confirmed_by"] == "voice"
        assert body["case"]["readback"] is None
        assert body["ack_text"] == "Vitals confirmed."
        extract.assert_not_called()

        # A correction overwrites the misheard values, including age
        correction = _ext(ATMIST(age=52, vitals=Vitals(hr=128)), "age 52 pulse 128")
        with patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=ASRResult("age 52, pulse 128", "test-asr"))), \
             patch("app.pipeline.extract_atmist", new=AsyncMock(return_value=correction)):
            r = client.post(f"/api/handover/{case['id']}/confirm", files={"audio": ("a.webm", b"1", "audio/webm")}, headers=EMT_AUTH)
        body = r.json()
        assert body["case"]["atmist"]["age"] == 52
        assert body["case"]["atmist"]["vitals"]["hr"] == 128
        assert body["case"]["atmist"]["vitals"]["sbp"] == 90  # untouched
        assert body["case"]["atmist"]["mechanism_or_complaint"] == "chest pain"
        assert body["case"]["vitals_confirmed_by"] == "correction"
        assert body["ack_text"] == "Corrected: 52 year male, Pulse 128."
        assert body["case"]["timeline"][-1]["source"] == "confirm"


def test_deny_keeps_readback_open_and_tap_confirms():
    with TestClient(app) as client:
        with patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=ASRResult("x", "test-asr"))), \
             patch("app.pipeline.extract_atmist", new=AsyncMock(return_value=_ext(SAMPLE, "x"))):
            case = client.post("/api/handover", files={"audio": ("a.webm", b"123", "audio/webm")}, headers=EMT_AUTH).json()["case"]
        with patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=ASRResult("no", "test-asr"))):
            body = client.post(f"/api/handover/{case['id']}/confirm", files={"audio": ("a.webm", b"1", "audio/webm")}, headers=EMT_AUTH).json()
        assert body["case"]["vitals_confirmed"] is False
        assert body["case"]["readback"] is not None
        assert "right number" in body["ack_text"]

        body = client.post(f"/api/cases/{case['id']}/confirm-vitals", headers=EMT_AUTH).json()
        assert body["case"]["vitals_confirmed_by"] == "tap"
        assert body["case"]["readback"] is None


def test_enroute_update_opens_new_readback_for_changed_vitals():
    with TestClient(app) as client:
        with patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=ASRResult("x", "test-asr"))), \
             patch("app.pipeline.extract_atmist", new=AsyncMock(return_value=_ext(SAMPLE, "x"))):
            case = client.post("/api/handover", files={"audio": ("a.webm", b"123", "audio/webm")}, headers=EMT_AUTH).json()["case"]
        client.post(f"/api/cases/{case['id']}/confirm-vitals", headers=EMT_AUTH)
        upd = _ext(ATMIST(vitals=Vitals(sbp=78, dbp=50), treatments=["IV saline"]), "BP 78 by 50")
        with patch("app.pipeline.transcribe_audio", new=AsyncMock(return_value=ASRResult("BP 78 by 50", "test-asr"))), \
             patch("app.pipeline.extract_atmist", new=AsyncMock(return_value=upd)):
            body = client.post(f"/api/handover/{case['id']}/update", files={"audio": ("a.webm", b"1", "audio/webm")}, headers=EMT_AUTH).json()
        assert body["case"]["readback"]["text"] == "Heard update: BP 78 over 50."
        assert body["case"]["vitals_confirmed"] is False
