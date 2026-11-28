"""Single-question missing-field follow-up selector."""

from typing import Literal, Optional
from app.schema import ATMIST, FollowUpPrompt

# Tamil and Hindi are written in their own scripts: a ta-IN / hi-IN voice (browser or generated mp3)
# reads native script correctly, but mispronounces Tamil or Hindi written in English letters.
PROMPTS: dict[str, dict[str, str]] = {
    "ask_avpu": {
        "en": "Is the patient alert and responding, or confused or unresponsive?",
        "ta": "நோயாளி சுயநினைவோடு பேசுகிறாரா, குழப்பமாக இருக்கிறாரா, அல்லது பதில் சொல்லவில்லையா?",
        "hi": "क्या मरीज़ होश में है और जवाब दे रहा है, या उलझन में या बेहोश है?",
    },
    "ask_onset": {
        "en": "How many minutes ago did the symptoms start?",
        "ta": "அறிகுறிகள் எத்தனை நிமிடங்களுக்கு முன்பு தொடங்கின?",
        "hi": "ये लक्षण कितने मिनट पहले शुरू हुए?",
    },
    "ask_rr": {
        "en": "What is the patient's respiratory rate per minute?",
        "ta": "நோயாளியின் சுவாச வேகம் நிமிடத்துக்கு எத்தனை?",
        "hi": "मरीज़ की सांस की गति प्रति मिनट कितनी है?",
    },
    "ask_allergies": {
        "en": "Does the patient have any known drug allergies?",
        "ta": "நோயாளிக்கு ஏதாவது மருந்து அலர்ஜி இருக்கா?",
        "hi": "क्या मरीज़ को किसी दवा से एलर्जी है?",
    },
    "ask_glucose": {
        "en": "What is the fingerstick blood sugar level?",
        "ta": "நோயாளியின் ரத்த சர்க்கரை அளவு என்ன?",
        "hi": "मरीज़ का ब्लड शुगर लेवल कितना है?",
    },
    "ask_eta": {
        "en": "What is your estimated arrival time in minutes?",
        "ta": "மருத்துவமனைக்கு வர இன்னும் எத்தனை நிமிடம் ஆகும்?",
        "hi": "अस्पताल पहुंचने में कितने मिनट लगेंगे?",
    },
    # Asked right after the vitals are read back
    "confirm_vitals": {
        "en": "Is that correct? Say correct, or say the right number.",
        "ta": "சரியா? சரின்னு சொல்லுங்க, இல்லன்னா சரியான நம்பர் சொல்லுங்க.",
        "hi": "क्या यह सही है? सही बोलिए, या सही नंबर बताइए।",
    },
    # Played on the phone when the ER taps Bay Ready (the bay number is shown on screen)
    "bay_ready": {
        "en": "E R bay confirmed ready.",
        "ta": "அவசர சிகிச்சை படுக்கை தயாராக உள்ளது.",
        "hi": "इमरजेंसी बे तैयार है।",
    },
}

# Questions asked by pick_followup (bay_ready is a confirmation, not a question)
QUESTION_IDS = ("ask_avpu", "ask_onset", "ask_rr", "ask_allergies", "ask_glucose", "ask_eta")


def _resolve_language(language_detected: Optional[str]) -> Literal["ta", "hi", "en"]:
    code = (language_detected or "en").lower()
    if code.startswith("ta"):
        return "ta"
    if code.startswith("hi"):
        return "hi"
    return "en"


def _needs_glucose_check(atmist: ATMIST) -> bool:
    v = atmist.vitals
    if v.avpu in ("C", "V", "P", "U") or (v.gcs is not None and v.gcs < 15):
        return True
    text = " ".join([atmist.mechanism_or_complaint or "", *atmist.injuries_findings]).lower()
    return any(term in text for term in ("stroke", "fast", "slurred", "weakness", "unconscious", "seizure"))


def pick_followup(atmist: ATMIST) -> Optional[FollowUpPrompt]:
    """Return at most ONE highest-priority missing critical field question."""
    lang = _resolve_language(atmist.language_detected)
    v = atmist.vitals

    checks: list[tuple[bool, str, str]] = [
        (v.avpu is None, "ask_avpu", "vitals.avpu"),
        (atmist.time_of_onset_min is None, "ask_onset", "time_of_onset_min"),
        (v.rr is None, "ask_rr", "vitals.rr"),
        (atmist.allergies is None, "ask_allergies", "allergies"),
        (_needs_glucose_check(atmist) and v.glucose_mgdl is None, "ask_glucose", "vitals.glucose_mgdl"),
        (atmist.eta_min is None, "ask_eta", "eta_min"),
    ]

    for is_missing, q_id, field in checks:
        if is_missing:
            return FollowUpPrompt(
                question_id=q_id,
                field=field,
                language=lang,
                prompt_text=PROMPTS[q_id][lang],
                prompt_text_en=PROMPTS[q_id]["en"],
            )
    return None

