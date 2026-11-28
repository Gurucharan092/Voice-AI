"""Unit tests for deterministic ESI rules and bay-prep checklist generation."""

from app.schema import ATMIST, Vitals
from app.scoring.esi import compute_esi
from app.scoring.news2 import compute_news2


def test_blueprint_sample_is_esi1_with_ecg_and_cath_lab():
    atmist = ATMIST(
        age=48,
        sex="M",
        time_of_onset_min=30,
        mechanism_or_complaint="chest pain",
        injuries_findings=["heavy sweating"],
        vitals=Vitals(sbp=90, dbp=60, hr=118, spo2=94),
        treatments=["aspirin"],
        eta_min=7,
    )
    news2 = compute_news2(atmist.vitals)
    esi = compute_esi(atmist, news2)
    assert esi.level == 1
    assert any("SBP 90 <=90" in t for t in esi.rule_trace)
    prep_ids = {item.id for item in esi.bay_prep}
    assert {"ecg_12", "cath_lab", "iv_bolus"}.issubset(prep_ids)


def test_stroke_triggers_esi2_and_ct_stroke_team():
    atmist = ATMIST(
        age=64,
        sex="F",
        mechanism_or_complaint="suspected stroke",
        injuries_findings=["left facial droop", "slurred speech"],
        vitals=Vitals(sbp=175, dbp=95, hr=88, avpu="A"),
    )
    esi = compute_esi(atmist, compute_news2(atmist.vitals))
    assert esi.level == 2
    prep_ids = {item.id for item in esi.bay_prep}
    assert {"ct_head", "stroke_team"}.issubset(prep_ids)


def test_major_trauma_hypotension_triggers_oneg_and_trauma_bay():
    atmist = ATMIST(
        age=28,
        sex="M",
        mechanism_or_complaint="motorcycle RTA trauma",
        vitals=Vitals(sbp=86, dbp=52, hr=124, spo2=92),
    )
    esi = compute_esi(atmist, compute_news2(atmist.vitals))
    assert esi.level == 1
    prep_ids = {item.id for item in esi.bay_prep}
    assert {"oneg_blood", "trauma_bay", "o2_airway"}.issubset(prep_ids)


def test_unresponsive_patient_is_always_esi1():
    atmist = ATMIST(
        mechanism_or_complaint="collapse",
        vitals=Vitals(avpu="U", sbp=120, hr=80),
    )
    esi = compute_esi(atmist, compute_news2(atmist.vitals))
    assert esi.level == 1


def test_minor_complaint_without_danger_vitals_is_esi4():
    atmist = ATMIST(
        age=22,
        sex="M",
        mechanism_or_complaint="ankle sprain",
        vitals=Vitals(sbp=118, hr=78, rr=16, spo2=99, avpu="A"),
    )
    esi = compute_esi(atmist, compute_news2(atmist.vitals))
    assert esi.level == 4



def test_simple_cut_is_esi4_even_when_minor_is_dropped():
    """The model wrote 'hand cut' (dropping 'minor') and the case came out ESI 3 instead of 4."""
    atmist = ATMIST(
        age=26, sex="M", mechanism_or_complaint="hand cut", injuries_findings=["hand cut"],
        vitals=Vitals(sbp=120, dbp=80, hr=76, rr=16, spo2=99, avpu="A"),
    )
    assert compute_esi(atmist, compute_news2(atmist.vitals)).level == 4


def test_cut_with_bleeding_is_not_minor():
    atmist = ATMIST(
        mechanism_or_complaint="deep hand cut", injuries_findings=["heavy bleeding"],
        vitals=Vitals(sbp=120, dbp=80, hr=88, rr=16, spo2=99, avpu="A"),
    )
    assert compute_esi(atmist, compute_news2(atmist.vitals)).level == 3
