"""Safety fixes found in the phone test (28 Nov)."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.extract import ExtractionOutcome
from app.main import app
from app.readback import build_readback, classify_reply
from app.schema import ATMIST, Vitals
from app.scoring.esi import compute_esi
from app.scoring.news2 import compute_news2


# --- consciousness is read back, because "U" alone makes a patient ESI 1
def test_readback_includes_consciousness():
    rb = build_readback(ATMIST(age=68, sex="F", vitals=Vitals(sbp=120, dbp=80, avpu="U")))
    assert any(i.field == "avpu" and i.value == "unresponsive" for i in rb.items)
    assert "consciousness: unresponsive" in rb.text


@pytest.mark.parametrize(
    "reply, kind",
    [
        ("no, responds to voice", "correction"),
        ("voice", "correction"),
        ("nahi, behosh nahi, hosh mein hai", "correction"),
        ("yes alert", "confirm"),
        ("correct", "confirm"),
        ("sari", "confirm"),
    ],
)
def test_consciousness_replies(reply, kind):
    assert classify_reply(reply) == kind


# --- an unknown patient is never "ESI 5, least urgent"
def test_no_complaint_is_provisional_esi3_not_esi5():
    atmist = ATMIST(age=22, vitals=Vitals(hr=80))
    esi = compute_esi(atmist, compute_news2(atmist.vitals))
    assert esi.level == 3 and "Provisional" in esi.label


def test_refill_is_still_esi5():
    atmist = ATMIST(mechanism_or_complaint="prescription refill", vitals=Vitals(sbp=120, hr=70, rr=14, spo2=99, avpu="A"))
    assert compute_esi(atmist, compute_news2(atmist.vitals)).level == 5


# --- a blank or garbled recording does not create a case
def _empty(transcript):
    return ExtractionOutcome(atmist=ATMIST(age=22), raw_llm_output="{}", provider="test", flags=[],
                             normalized_transcript=transcript)


def test_empty_handover_is_rejected_and_creates_no_case():
    with TestClient(app) as client:
        with patch("app.pipeline.extract_atmist", new=AsyncMock(return_value=_empty("uh 22"))):
            r = client.post(
                "/api/handover/text",
                json={"transcript": "uh 22", "mode": "initial"},
                headers={"Authorization": "Bearer emt-test-token"},
            )
        assert r.status_code == 422
        assert "Didn't catch a handover" in r.json()["detail"]
        assert client.get("/api/cases", headers={"Authorization": "Bearer er-test-token"}).json() == []
