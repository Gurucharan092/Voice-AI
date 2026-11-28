"""Spoken read-back of the extracted vitals, and classification of the paramedic's reply.

Speech-to-text can mishear numbers over a siren (122 -> 120, 52 -> 50) and the wrong number is then
really in the transcript, so no automatic check can catch it. The phone therefore reads the numbers
back and the paramedic answers "correct" or says the right value. Both steps are deterministic:
no AI model decides what was read back or whether the reply was a yes.
"""

import re
from typing import Iterable, Literal, Optional

from app.followup import PROMPTS, _resolve_language
from app.schema import ATMIST, Readback, ReadbackItem

ReplyKind = Literal["confirm", "correction", "deny", "unclear"]

# Order = the order a handover is usually given in
_ITEMS: tuple[tuple[str, str], ...] = (
    ("patient", "Patient"),
    ("bp", "BP"),
    ("hr", "Pulse"),
    ("spo2", "SpO2"),
    ("rr", "Resp. rate"),
    ("avpu", "Consciousness"),
    ("temp_c", "Temp"),
    ("glucose_mgdl", "Sugar"),
    ("gcs", "GCS"),
    ("eta_min", "ETA"),
)

_SEX_WORDS = {"M": "male", "F": "female", "O": "patient"}
# Consciousness alone can make a patient ESI 1 (U), and "eyes opening" misheard as "cold" once set U
# wrongly in testing, so it is read back like a number.
_AVPU_WORDS = {"A": "alert", "C": "confused", "V": "responds to voice", "P": "responds to pain", "U": "unresponsive"}
# A reply naming a consciousness level is a correction, like a reply with a number
_AVPU_REPLY_WORDS = (
    "alert", "confused", "voice", "pain", "unresponsive", "not responding", "unconscious", "drowsy",
    "behosh", "hosh", "bezosh", "mayakkam", "बेहोश", "होश", "மயக்கம்",
)

_AFFIRM = (
    # English
    "correct", "yes", "yeah", "yep", "yup", "right", "ok", "okay", "confirmed", "confirm", "affirmative",
    "all correct", "that's right", "thats right",
    # Tamil (English letters and Tamil script)
    "sari", "seri", "sariya", "sarithan", "saridhaan", "aama", "aamaa", "ama", "amam", "aamam",
    "சரி", "சரிதான்", "ஆமா", "ஆமாம்",
    # Hindi (English letters and Devanagari)
    "haan", "han", "haa", "ha", "ji", "haan ji", "sahi", "sahi hai", "theek", "thik", "theek hai", "bilkul",
    "हाँ", "हां", "हा", "जी", "सही", "ठीक", "बिल्कुल",
)
_DENY = (
    "no", "nope", "wrong", "incorrect", "not correct", "galat", "nahi", "nahin", "illa", "illai",
    "thappu", "தப்பு", "இல்ல", "இல்லை", "नहीं", "गलत",
)


def _has_word(text: str, words: Iterable[str]) -> bool:
    for w in words:
        if re.search(r"(?<![\w஀-௿ऀ-ॿ])" + re.escape(w) + r"(?![\w஀-௿ऀ-ॿ])", text):
            return True
    return False


def classify_reply(transcript: str) -> ReplyKind:
    """'correct' / 'sari' / 'haan' -> confirm; any number -> correction; 'no' alone -> deny."""
    text = (transcript or "").strip().lower()
    if not text:
        return "unclear"
    if re.search(r"\d", text):
        return "correction"
    # "no, responds to voice" or just "voice" corrects consciousness; "yes, alert" is a plain yes
    if _has_word(text, _AVPU_REPLY_WORDS) and (_has_word(text, _DENY) or not _has_word(text, _AFFIRM)):
        return "correction"
    if _has_word(text, _DENY) and not _has_word(text, ("not wrong", "no problem")):
        return "deny"
    if _has_word(text, _AFFIRM):
        return "confirm"
    return "unclear"


def _fmt_temp(t: float) -> str:
    return f"{t:.1f}".rstrip("0").rstrip(".")


def build_readback(atmist: ATMIST, only: Optional[set[str]] = None, prefix: str = "Heard") -> Optional[Readback]:
    """Read back the numbers on the case. `only` limits it to fields that just changed (en-route updates)."""
    v = atmist.vitals
    values: dict[str, Optional[str]] = {
        "patient": (f"{atmist.age} year {_SEX_WORDS.get(atmist.sex or '', '')}".strip()
                    if atmist.age is not None else None),
        "bp": (f"{v.sbp} over {v.dbp}" if v.sbp is not None and v.dbp is not None
               else (str(v.sbp) if v.sbp is not None else None)),
        "hr": str(v.hr) if v.hr is not None else None,
        "spo2": str(v.spo2) if v.spo2 is not None else None,
        "rr": str(v.rr) if v.rr is not None else None,
        "temp_c": _fmt_temp(v.temp_c) if v.temp_c is not None else None,
        "glucose_mgdl": str(v.glucose_mgdl) if v.glucose_mgdl is not None else None,
        "gcs": str(v.gcs) if v.gcs is not None else None,
        "avpu": _AVPU_WORDS.get(v.avpu) if v.avpu else None,
        "eta_min": f"{atmist.eta_min} minutes" if atmist.eta_min is not None else None,
    }
    items = [ReadbackItem(field=f, label=label, value=values[f])
             for f, label in _ITEMS
             if values[f] is not None and (only is None or f in only)]
    # Only worth confirming when there is at least one vital sign, not just age / ETA
    if not any(i.field not in ("patient", "eta_min") for i in items):
        return None

    spoken = []
    for i in items:
        if i.field == "patient":
            spoken.append(i.value)
        elif i.field == "eta_min":
            spoken.append(f"arriving in {i.value}")
        elif i.field == "temp_c":
            spoken.append(f"temperature {i.value}")
        elif i.field == "spo2":
            spoken.append(f"S P O 2 {i.value}")
        elif i.field == "avpu":
            spoken.append(f"consciousness: {i.value}")
        else:
            spoken.append(f"{i.label} {i.value}")
    lang = _resolve_language(atmist.language_detected)
    return Readback(
        text=f"{prefix}: " + ", ".join(spoken) + ".",
        items=items,
        language=lang,
        prompt_text=PROMPTS["confirm_vitals"][lang],
        prompt_text_en=PROMPTS["confirm_vitals"]["en"],
    )


def changed_readback_fields(changed: dict) -> set[str]:
    """Map pipeline change keys ('vitals.sbp', 'eta_min', 'age') to read-back fields."""
    out: set[str] = set()
    for key in changed:
        name = key.split(".", 1)[-1]
        if name in ("sbp", "dbp"):
            out.add("bp")
        elif name in ("age", "sex"):
            out.add("patient")
        elif name in ("hr", "spo2", "rr", "temp_c", "glucose_mgdl", "gcs", "eta_min", "avpu"):
            out.add(name)
    return out
