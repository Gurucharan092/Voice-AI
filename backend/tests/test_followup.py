"""Tests for single-question missing-field follow-up priority."""

from app.followup import pick_followup
from app.schema import ATMIST, Vitals


def test_followup_priority_order():
    # Missing AVPU comes first
    case1 = ATMIST(language_detected="ta-en", vitals=Vitals(sbp=90, hr=118, spo2=94))
    q1 = pick_followup(case1)
    assert q1 is not None
    assert q1.question_id == "ask_avpu"
    assert q1.language == "ta"

    # Once AVPU is filled, onset comes next
    case2 = ATMIST(language_detected="hi-en", vitals=Vitals(avpu="A"))
    q2 = pick_followup(case2)
    assert q2 is not None
    assert q2.question_id == "ask_onset"
    assert q2.language == "hi"

    # Once onset, RR, allergies filled; glucose is asked ONLY for stroke/altered mental status
    stroke_case = ATMIST(
        mechanism_or_complaint="suspected stroke",
        time_of_onset_min=20,
        allergies=["none"],
        eta_min=8,
        vitals=Vitals(avpu="A", rr=18, glucose_mgdl=None),
    )
    q3 = pick_followup(stroke_case)
    assert q3 is not None
    assert q3.question_id == "ask_glucose"

    # Non-stroke alert patient skips glucose and asks ETA
    chest_case = ATMIST(
        mechanism_or_complaint="chest pain",
        time_of_onset_min=20,
        allergies=["none"],
        eta_min=None,
        vitals=Vitals(avpu="A", rr=18, glucose_mgdl=None),
    )
    q4 = pick_followup(chest_case)
    assert q4 is not None
    assert q4.question_id == "ask_eta"

    # All critical fields present -> None
    complete = ATMIST(
        mechanism_or_complaint="chest pain",
        time_of_onset_min=20,
        allergies=["none"],
        eta_min=5,
        vitals=Vitals(avpu="A", rr=18),
    )
    assert pick_followup(complete) is None



def test_prompts_use_native_script_and_carry_english():
    import re
    from app.followup import PROMPTS, QUESTION_IDS

    for qid in (*QUESTION_IDS, "bay_ready"):
        assert re.search(r"[஀-௿]", PROMPTS[qid]["ta"]), f"{qid} Tamil prompt is not in Tamil script"
        assert re.search(r"[ऀ-ॿ]", PROMPTS[qid]["hi"]), f"{qid} Hindi prompt is not in Devanagari"

    q = pick_followup(ATMIST(language_detected="ta-en"))
    assert q.prompt_text_en == PROMPTS[q.question_id]["en"]
