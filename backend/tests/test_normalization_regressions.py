"""Regression tests: normalisation must never change a spoken vital sign."""

import pytest

from app.extract import normalize_transcript, validate_and_sanitize_atmist


@pytest.mark.parametrize(
    "spoken, must_contain, must_not_contain",
    [
        # A number followed by a time unit is never joined to the vital before it
        ("SpO2 90 5 minutes-la vandhuduvom", "SpO2 90", "95"),
        ("BP 130 by 80 5 minutes la varuvom", "130/80", "/85"),
        ("pulse 90 2 hours-aa irukku", "pulse 90", "92"),
        ("SpO2 90 4 litres oxygen", "SpO2 90", "94"),
        ("pulse hundred 5 minutes", "pulse 100", "105"),
        # No joining outside a vital keyword
        ("age 20 3 hours back fall", "20 3 hours", "23"),
        # Colliding words stay as words
        ("chest pain ke saath sweating", "saath", "60"),
        ("oxygen de do, pulse 110", "de do", "de 2"),
        ("patient bed மேல் irukkaan", "மேல்", "male"),
    ],
)
def test_normalisation_does_not_alter_vitals(spoken, must_contain, must_not_contain):
    norm = normalize_transcript(spoken)
    assert must_contain in norm
    assert must_not_contain not in norm


@pytest.mark.parametrize(
    "spoken, expected",
    [
        ("pulse 1 18, BP 90 by 60", "pulse 118"),
        ("BP 1 30 by 80", "BP 130/80"),
        ("RR 20 8 per minute", "RR 28"),
        ("SpO 280 8", "SpO2 88"),
        ("Spo 2S 94", "SpO2 94"),
        ("pulse one hundred eighteen", "pulse 118"),
        ("pulse one hundred and ten", "pulse 110"),
        ("glucose two hundred fifty", "glucose 250"),
        ("BP ninety by sixty", "BP 90/60"),
        ("பல்ஸ் 1 18", "pulse 118"),
    ],
)
def test_split_numbers_still_join_after_vital_keyword(spoken, expected):
    assert expected in normalize_transcript(spoken)


def test_digit_check_rejects_value_not_spoken_after_fix():
    """With the old bug, '95' appeared in the transcript and a hallucinated SpO2 95 passed the check."""
    transcript = normalize_transcript("SpO2 90 5 minutes-la vandhuduvom")
    atmist, flags = validate_and_sanitize_atmist({"vitals": {"spo2": 95}}, transcript)
    assert atmist.vitals.spo2 is None
    assert any(f.field == "vitals.spo2" for f in flags)

    atmist, _ = validate_and_sanitize_atmist({"vitals": {"spo2": 90}}, transcript)
    assert atmist.vitals.spo2 == 90


@pytest.mark.parametrize(
    "heard, expected",
    [
        ("dextrose 4 start paniton", "dextrose IV start"),
        ("4 saline laga diya", "IV saline"),
        ("4 axes established", "IV access established"),
    ],
)
def test_iv_misheard_as_four_is_restored(heard, expected):
    assert expected in normalize_transcript(heard)


def test_four_followed_by_time_unit_is_left_alone():
    assert "saline 4 hours" in normalize_transcript("saline 4 hours ago")


@pytest.mark.parametrize(
    "spoken, code",
    [
        ("19 male, fracture after fall, alert, BP 122 by 78", "A"),
        ("70 male, hypoglycemia, AVPU pain, sugar 48", "P"),
        ("67 male, behoshi, pain pe respond karta hai", "P"),
        ("72 female, post-ictal, responds only to voice", "V"),
        ("25 male, head injury, unresponsive-aa irukkaan", "U"),
        ("cath lab alert please, patient confused", "C"),
        ("not alert, drowsy", None),
        ("chest pain, BP 90 by 60", None),
    ],
)
def test_avpu_keywords(spoken, code):
    from app.extract import avpu_from_transcript

    assert avpu_from_transcript(normalize_transcript(spoken)) == code


@pytest.mark.parametrize(
    "heard, expected",
    [
        ("70 to female, postictal seizure", "72 female"),
        ("50 to female, chest tightness", "52 female"),
        ("BP 10 to by 68, pulse 108", "BP 102/68"),
    ],
)
def test_two_heard_as_to_is_restored(heard, expected):
    assert expected in normalize_transcript(heard)


@pytest.mark.parametrize("text", ["referred to hospital, 5 to 10 minutes", "BP 120 to 130 range", "40 to 50 years old"])
def test_ordinary_to_is_untouched(text):
    assert normalize_transcript(text).replace("  ", " ") == text
