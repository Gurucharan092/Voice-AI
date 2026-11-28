"""Tests for transcript normalization, sanity bounds, and hallucination checks."""

from app.extract import _rule_based_fallback_parse, normalize_transcript, validate_and_sanitize_atmist


def test_normalize_units_and_indic_numbers():
    norm = normalize_transcript("BP thonnooru by aruvathu, sugar 250, pulse pachas")
    assert "90/60" in norm
    assert "glucose 250" in norm
    assert "50" in norm


def test_rule_based_fallback_parses_diverse_cases():
    stroke = _rule_based_fallback_parse(normalize_transcript("60 female stroke left side weakness BP 180 by 100 pulse 88 sugar 240 alert ETA 10 min"))
    assert stroke.age == 60
    assert stroke.sex == "F"
    assert stroke.mechanism_or_complaint == "suspected stroke"
    assert stroke.vitals.sbp == 180
    assert stroke.vitals.dbp == 100
    assert stroke.vitals.hr == 88
    assert stroke.vitals.glucose_mgdl == 240
    assert stroke.vitals.avpu == "A"
    assert stroke.eta_min == 10

    trauma = _rule_based_fallback_parse(normalize_transcript("25 male motorcycle accident bleeding BP 84 by 50 pulse 128 SpO2 91 oxygen started"))
    assert trauma.age == 25
    assert trauma.sex == "M"
    assert trauma.vitals.sbp == 84
    assert trauma.vitals.spo2 == 91
    assert trauma.vitals.on_oxygen is True
    assert "oxygen" in trauma.treatments


def test_tamil_and_hindi_scripts_parse_cleanly():
    tamil = _rule_based_fallback_parse(
        normalize_transcript("48 வயது ஆண் நெஞ்சு வலி பிபி 90/60 பல்ஸ் 118 ஆஸ்பிரின்")
    )
    assert tamil.age == 48
    assert tamil.sex == "M"
    assert tamil.mechanism_or_complaint == "chest pain"
    assert tamil.vitals.sbp == 90
    assert tamil.vitals.hr == 118
    assert "aspirin" in tamil.treatments

    hindi = _rule_based_fallback_parse(
        normalize_transcript("55 महिला सीने में दर्द बीपी 100/70 पल्स 112 पसीना")
    )
    assert hindi.age == 55
    assert hindi.sex == "F"
    assert hindi.mechanism_or_complaint == "chest pain"
    assert hindi.vitals.sbp == 100
    assert hindi.vitals.hr == 112
    assert "heavy sweating" in hindi.injuries_findings


def test_code_switched_tanglish_respiratory_case():
    text = (
        "55 male, moochu vida kashtam 2 hours-aa irukku, wheezing, "
        "BP 130 by 80, pulse 112, RR 28, SpO2 88, nebulizer kuduthutom, "
        "5 minutes-la vandhuduvom."
    )
    parsed = _rule_based_fallback_parse(normalize_transcript(text))
    assert parsed.age == 55
    assert parsed.sex == "M"
    assert parsed.time_of_onset_min == 120
    assert parsed.mechanism_or_complaint == "shortness of breath"
    assert "wheezing" in parsed.injuries_findings
    assert parsed.vitals.sbp == 130
    assert parsed.vitals.dbp == 80
    assert parsed.vitals.hr == 112
    assert parsed.vitals.rr == 28
    assert parsed.vitals.spo2 == 88
    assert "nebulizer" in parsed.treatments
    assert parsed.eta_min == 5


def test_chrome_tamil_and_english_asr_artifacts():
    chrome_ta = (
        "50 இயர் ஓல்ட் ஃபீமேல். மூச்சுவிட கஷ்டமா இருக்கு. "
        "பிபி ஒன் தேர்ட்டி பை 80 பல்ஸ் 120 ஆர்ஆர் ட்வெண்ட்டி எயிட் "
        "எஸ்பிஓ 280 எயிட் நெபுலைசர் கொடுத்துட்டோம். ஃபைவ் மினிட்ஸில் வந்துடுவோம்."
    )
    parsed_ta = _rule_based_fallback_parse(normalize_transcript(chrome_ta))
    assert parsed_ta.age == 50
    assert parsed_ta.sex == "F"
    assert parsed_ta.mechanism_or_complaint == "shortness of breath"
    assert parsed_ta.vitals.sbp == 130
    assert parsed_ta.vitals.dbp == 80
    assert parsed_ta.vitals.hr == 120
    assert parsed_ta.vitals.rr == 28
    assert parsed_ta.vitals.spo2 == 88
    assert "nebulizer" in parsed_ta.treatments
    assert parsed_ta.eta_min == 5

    chrome_en = "48 year old male, severe chest pain. BP 90 X 60, Pulse 118, Spo 2S 94 Aspirin given. We will reach by 7 minutes."
    parsed_en = _rule_based_fallback_parse(normalize_transcript(chrome_en))
    assert parsed_en.vitals.sbp == 90
    assert parsed_en.vitals.dbp == 60
    assert parsed_en.vitals.spo2 == 94
    assert parsed_en.eta_min == 7


def test_out_of_range_vitals_are_dropped_and_flagged():
    raw_llm = {
        "age": 45,
        "vitals": {"sbp": 950, "hr": 120, "spo2": 105, "rr": 18},
    }
    atmist, flags = validate_and_sanitize_atmist(raw_llm, "age 45 BP 950 HR 120 SpO2 105 RR 18")
    assert atmist.vitals.sbp is None
    assert atmist.vitals.spo2 is None
    assert atmist.vitals.hr == 120
    assert atmist.vitals.rr == 18
    flagged_fields = {f.field for f in flags}
    assert "vitals.sbp" in flagged_fields
    assert "vitals.spo2" in flagged_fields


def test_hallucinated_vital_absent_from_transcript_is_dropped():
    raw_llm = {
        "age": 50,
        "vitals": {"sbp": 120, "hr": 88, "spo2": 98},
    }
    # Transcript never mentions 88 or 98!
    atmist, flags = validate_and_sanitize_atmist(raw_llm, "50 year old male BP 120/80")
    assert atmist.vitals.sbp == 120
    assert atmist.vitals.hr is None
    assert atmist.vitals.spo2 is None
    assert any(f.field == "vitals.hr" for f in flags)
    assert any(f.field == "vitals.spo2" for f in flags)

