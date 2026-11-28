"""Tests for <160-character 2G SMS encoder and decoder round-trips."""

import pytest
from app.schema import ATMIST, Vitals
from app.sms import decode_sms_packet, encode_sms_packet


def test_sms_round_trip_matches_blueprint_example():
    src = ATMIST(
        age=48,
        sex="M",
        time_of_onset_min=30,
        mechanism_or_complaint="chest pain",
        vitals=Vitals(sbp=90, dbp=60, hr=118, spo2=94),
        treatments=["aspirin"],
        eta_min=7,
    )
    packet = encode_sms_packet(src, esi_level=1)
    assert packet == "GH1|M48|CHEST_PAIN_30M|BP90/60|HR118|SPO94|ASPIRIN|ESI1|ETA7M"
    assert len(packet) < 160

    decoded, claimed_esi = decode_sms_packet(packet)
    assert claimed_esi == 1
    assert decoded.age == 48
    assert decoded.sex == "M"
    assert decoded.time_of_onset_min == 30
    assert decoded.vitals.sbp == 90
    assert decoded.vitals.dbp == 60
    assert decoded.vitals.hr == 118
    assert decoded.vitals.spo2 == 94
    assert decoded.eta_min == 7


def test_sms_always_under_160_chars():
    long_case = ATMIST(
        age=75,
        sex="F",
        time_of_onset_min=120,
        mechanism_or_complaint="severe multi-system high speed motorcycle trauma with airway compromise",
        vitals=Vitals(sbp=80, dbp=50, hr=135, spo2=88, rr=28, avpu="P"),
        treatments=["tranexamic acid and large bore IV normal saline"],
        eta_min=12,
    )
    packet = encode_sms_packet(long_case, esi_level=1)
    assert len(packet) < 160
    decoded, claimed_esi = decode_sms_packet(packet)
    assert claimed_esi == 1
    assert decoded.vitals.sbp == 80
    assert decoded.vitals.hr == 135


def test_invalid_sms_header_raises():
    with pytest.raises(ValueError):
        decode_sms_packet("BAD|M48|CHEST")



def test_case_reference_round_trip_and_blueprint_packet_unchanged():
    from app.sms import extract_case_ref

    src = ATMIST(age=48, sex="M", mechanism_or_complaint="chest pain", vitals=Vitals(sbp=90, dbp=60), eta_min=7)
    plain = encode_sms_packet(src, esi_level=1)
    with_ref = encode_sms_packet(src, esi_level=1, case_id="GH-A1B2C3")
    assert extract_case_ref(plain) is None
    assert with_ref == plain + "|#A1B2C3"
    assert extract_case_ref(with_ref) == "GH-A1B2C3"
    decoded, _ = decode_sms_packet(with_ref)
    assert decoded.vitals.sbp == 90
    assert all("#" not in t for t in decoded.treatments)


def test_case_reference_survives_trimming():
    from app.sms import extract_case_ref

    long_case = ATMIST(
        age=75, sex="F", time_of_onset_min=120,
        mechanism_or_complaint="severe multi-system high speed motorcycle trauma with airway compromise",
        vitals=Vitals(sbp=80, dbp=50, hr=135, spo2=88, rr=28, avpu="P"),
        treatments=["tranexamic acid and large bore IV normal saline"], eta_min=12,
    )
    packet = encode_sms_packet(long_case, esi_level=1, case_id="GH-ZZ9Y8X")
    assert len(packet) < 160
    assert extract_case_ref(packet) == "GH-ZZ9Y8X"


def test_shared_vectors_match_python_encoder():
    """shared/sms_vectors.json is also checked against the TypeScript encoder (frontend: npm run test:sms)."""
    import json
    from pathlib import Path

    vectors = json.loads((Path(__file__).resolve().parents[2] / "shared" / "sms_vectors.json").read_text())
    assert len(vectors) >= 4
    for v in vectors:
        atmist = ATMIST.model_validate(v["atmist"])
        assert encode_sms_packet(atmist, v["esi"], v.get("case_id")) == v["packet"], v["name"]


def test_sms_ingest_updates_existing_case_instead_of_duplicating():
    from fastapi.testclient import TestClient
    from app.main import app

    er_auth = {"Authorization": "Bearer er-test-token"}
    with TestClient(app) as client:
        first = client.post(
            "/api/sms/ingest",
            json={"packet": "GH1|M48|CHEST_PAIN_30M|BP90/60|HR118|ESI1|ETA7M"},
            headers=er_auth,
        )
        assert first.status_code == 200
        case_id = first.json()["case"]["id"]
        n_before = len(client.get("/api/cases", headers=er_auth).json())

        ref = "#" + case_id.removeprefix("GH-")
        second = client.post(
            "/api/sms/ingest",
            json={"packet": f"GH1|M48|CHEST_PAIN_30M|BP78/50|HR124|ESI1|ETA4M|{ref}"},
            headers=er_auth,
        )
        assert second.status_code == 200
        body = second.json()["case"]
        assert body["id"] == case_id
        assert body["atmist"]["vitals"]["sbp"] == 78
        assert body["atmist"]["eta_min"] == 4
        assert body["timeline"][-1]["source"] == "sms"
        assert len(client.get("/api/cases", headers=er_auth).json()) == n_before
