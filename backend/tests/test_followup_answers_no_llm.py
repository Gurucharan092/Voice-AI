"""Follow-up answers with no cloud LLM: a bare value ("24", "ten minutes", "voice") must fill the
field the question asked about, so the same question is not asked again."""

import pytest

from app.config import get_settings
from app.extract import _join_answer_numbers, _rule_based_fallback_parse, normalize_transcript
from app.pipeline import process_followup_answer, process_new_handover


def _parse(answer: str, question_id: str):
    normalized = _join_answer_numbers(normalize_transcript(answer), question_id)
    return _rule_based_fallback_parse(normalized, question_id=question_id)


@pytest.mark.parametrize(
    "answer,expected",
    [("24", 24), ("Twenty four", 24), ("twenty-four", 24), ("24 per minute", 24), ("It is 22", 22)],
)
def test_bare_respiratory_rate_answer(answer, expected):
    assert _parse(answer, "ask_rr").vitals.rr == expected


@pytest.mark.parametrize("answer,expected", [("110", 110), ("One hundred ten", 110), ("110 mg/dL", 110)])
def test_bare_glucose_answer(answer, expected):
    assert _parse(answer, "ask_glucose").vitals.glucose_mgdl == expected


@pytest.mark.parametrize("answer,expected", [("10", 10), ("Ten minutes", 10), ("In 15 mins", 15)])
def test_bare_eta_answer(answer, expected):
    assert _parse(answer, "ask_eta").eta_min == expected


@pytest.mark.parametrize("answer,expected", [("30 minutes", 30), ("Half an hour", 30), ("1 hour", 60)])
def test_bare_onset_answer(answer, expected):
    assert _parse(answer, "ask_onset").time_of_onset_min == expected


@pytest.mark.parametrize(
    "answer,expected", [("Alert", "A"), ("Voice", "V"), ("verbal", "V"), ("Pain", "P"), ("Unresponsive", "U")]
)
def test_bare_avpu_answer(answer, expected):
    assert _parse(answer, "ask_avpu").vitals.avpu == expected


@pytest.mark.parametrize(
    "answer,expected",
    [
        ("No", ["none"]),
        ("Nil", ["none"]),
        ("NKDA", ["none"]),
        ("Penicillin", ["penicillin"]),
        ("Yes, allergic to penicillin", ["penicillin"]),
        ("Don't know", ["unknown"]),
        ("Unknown", ["unknown"]),
    ],
)
def test_bare_allergy_answer(answer, expected):
    assert _parse(answer, "ask_allergies").allergies == expected


def test_full_handovers_do_not_join_unrelated_numbers():
    # Number joining is only for short answers to number questions
    assert _join_answer_numbers("SpO2 90 5 minutes", None) == "SpO2 90 5 minutes"


@pytest.mark.asyncio
async def test_followup_questions_advance_without_cloud_ai(monkeypatch):
    for key in ("GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("MOCK_AI_FALLBACK", "true")
    get_settings.cache_clear()
    audio = b"x" * 100

    case = await process_new_handover(
        audio, "a.webm", "audio/webm",
        transcript_hint="58 year old male, chest pain since 30 minutes, BP 90 by 60, pulse 120, SpO2 91, ETA 10 minutes",
    )
    asked = []
    for answer in ("Alert", "Twenty four", "No"):
        asked.append(case.followup.question_id)
        case = await process_followup_answer(case.id, audio, "a.webm", "audio/webm", transcript_hint=answer)

    assert asked == ["ask_avpu", "ask_rr", "ask_allergies"]
    assert case.atmist.vitals.avpu == "A"
    assert case.atmist.vitals.rr == 24
    assert case.atmist.allergies == ["none"]
    assert case.followup is None


@pytest.mark.parametrize(
    "spoken",
    ["58 male, nenju vali 30 minutes-aa irukku", "58-year-old female, nengivali 30 minutes-aa irukku",
     "nenjil vali", "seene mein dard 20 minute se", "Nenju-vali since 1 hour"],
)
def test_romanised_tamil_hindi_chest_pain(spoken):
    normalized = normalize_transcript(spoken)
    assert "chest pain" in normalized.lower()
    assert _rule_based_fallback_parse(normalized).mechanism_or_complaint == "chest pain"


def _grounded(spoken: str):
    from app.extract import validate_and_sanitize_atmist

    normalized = normalize_transcript(spoken)
    atmist, _ = validate_and_sanitize_atmist(_rule_based_fallback_parse(normalized).model_dump(), normalized)
    return atmist


def test_hindi_stroke_handover_without_keys():
    """Spoken on the GitHub (no-key) build, 30 Nov: complaint used to be the raw transcript,
    age 65 (corrected to 67 in speech) and AVPU U from "बेहोश नहीं" (NOT unconscious)."""
    a = _grounded(
        "65 female... actually 67 female, 40 minute पहले अचानक left side हाथ पैर काम करना बंद कर दिया, "
        "बोल नहीं पा रही, BP 185 by 105, pulse 92, SpO2 95, RR 20, sugar 140, बेहोश नहीं है, "
        "oxygen दिया, कोई allergy नहीं, 10 minute में पहुंचेंगे"
    )
    assert (a.age, a.sex, a.mechanism_or_complaint) == (67, "F", "suspected stroke")
    assert a.time_of_onset_min == 40 and a.eta_min == 10
    assert a.vitals.avpu == "A", "'बेहोश नहीं' means NOT unconscious"
    assert a.vitals.on_oxygen is True and a.allergies == ["none"]
    assert (a.vitals.sbp, a.vitals.dbp, a.vitals.glucose_mgdl) == (185, 105, 140)


def test_bike_slip_is_road_traffic_trauma():
    a = _grounded("29 male, bike slip, right leg fracture, severe bleeding, 30 minutes ago, BP 90 by 60, pulse 118")
    assert a.mechanism_or_complaint == "road traffic accident trauma"
    assert "fracture" in a.injuries_findings and "bleeding" in a.injuries_findings


def test_unknown_complaint_is_left_empty_not_the_transcript():
    a = _grounded("55 male, kuch samajh nahi aa raha, BP 130 by 80, pulse 88")
    assert a.mechanism_or_complaint is None


@pytest.mark.parametrize("spoken", ["patient is not unconscious", "not unresponsive, talking", "बेहोश नहीं है"])
def test_negated_unconscious_is_not_avpu_u(spoken):
    assert _grounded(spoken).vitals.avpu != "U"
