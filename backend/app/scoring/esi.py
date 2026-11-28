"""Deterministic ESI triage & bay-prep checklist engine."""

import re
from app.schema import ATMIST, BayPrepItem, ESIResult, NEWS2Result


CHEST_PAIN_TERMS = ("chest pain", "angina", "cardiac", "stemi", "heart attack", "tightness")
STROKE_TERMS = ("stroke", "fast-positive", "fast positive", "slurred", "facial droop", "hemiparesis", "aphasia")
TRAUMA_TERMS = ("trauma", "rta", "accident", "crash", "fracture", "hemorrhage", "stab", "crush")
CARDIAC_ARREST_TERMS = ("pulseless", "cardiac arrest", "apnoea", "apnea", "not breathing", "cpr")
HIGH_RISK_TERMS = ("shortness of breath", "dyspnea", "seizure", "anaphylaxis", "poisoning", "overdose", "unconscious", "syncope")
MINOR_TERMS = ("minor", "sprain", "cut", "laceration", "abrasion", "bruise", "contusion", "rash", "refill", "mild")
# A "cut" stops being minor when any of these is said with it
NOT_MINOR_TERMS = ("bleeding", "hemorrhage", "haemorrhage", "deep", "amputation", "stab", "gunshot", "crush", "head injury")


def _combined_text(atmist: ATMIST) -> str:
    parts = [atmist.mechanism_or_complaint or ""]
    parts.extend(atmist.injuries_findings or [])
    return " ".join(parts).lower()


def _has_any(text: str, terms: tuple[str, ...]) -> bool:
    return any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text) for term in terms)


def build_bay_prep(atmist: ATMIST, existing_checked: dict[str, bool] | None = None) -> list[BayPrepItem]:
    """Deterministically map clinical triggers and vitals to bay-prep checklist items."""
    text = _combined_text(atmist)
    v = atmist.vitals
    checked_map = existing_checked or {}
    items: list[BayPrepItem] = []

    def add(item_id: str, label: str, reason: str) -> None:
        if any(i.id == item_id for i in items):
            return
        items.append(
            BayPrepItem(
                id=item_id,
                label=label,
                reason=reason,
                checked=checked_map.get(item_id, False),
            )
        )

    if _has_any(text, CHEST_PAIN_TERMS):
        add("ecg_12", "12-lead ECG at bedside", "Trigger: chest pain")
        add("cath_lab", "Cath lab pre-alert", "Trigger: suspected acute coronary syndrome")

    if _has_any(text, STROKE_TERMS):
        add("ct_head", "CT head STAT slot", "Trigger: stroke / FAST-positive signs")
        add("stroke_team", "Activate stroke team", "Trigger: stroke / FAST-positive signs")

    if _has_any(text, TRAUMA_TERMS) and v.sbp is not None and v.sbp <= 90:
        add("oneg_blood", "2 units O-negative PRBCs", f"Trigger: major trauma + SBP {v.sbp} <=90")
        add("trauma_bay", "Prep Trauma / Resus bay", f"Trigger: major trauma + SBP {v.sbp} <=90")

    if v.sbp is not None and v.sbp <= 90:
        add("iv_bolus", "2 large-bore IVs + NS bolus", f"Trigger: hypotension (SBP {v.sbp} <=90)")

    if v.spo2 is not None and v.spo2 <= 93:
        add("o2_airway", "High-flow O2 + airway kit", f"Trigger: hypoxia (SpO2 {v.spo2}% <=93)")

    if v.glucose_mgdl is not None and v.glucose_mgdl < 70:
        add("dextrose", "IV Dextrose (D50) ready", f"Trigger: hypoglycemia (glucose {v.glucose_mgdl} mg/dL)")

    if v.avpu in ("P", "U") or (v.gcs is not None and v.gcs <= 8):
        add("airway_suction", "Intubation tray + suction ready", "Trigger: severe altered consciousness")

    if not items:
        add("triage_bed", "Standard triage monitoring bay", "Baseline intake preparation")

    return items


def compute_esi(
    atmist: ATMIST,
    news2: NEWS2Result,
    existing_checked: dict[str, bool] | None = None,
) -> ESIResult:
    """Compute ESI Level 1-5 using strict ordered rules and return rule traces."""
    v = atmist.vitals
    text = _combined_text(atmist)
    traces: list[str] = []

    is_chest_pain = _has_any(text, CHEST_PAIN_TERMS)
    is_stroke = _has_any(text, STROKE_TERMS)
    is_trauma = _has_any(text, TRAUMA_TERMS)
    is_arrest = _has_any(text, CARDIAC_ARREST_TERMS)
    is_high_risk = _has_any(text, HIGH_RISK_TERMS)

    # ESI Level 1: Immediate life-saving intervention
    if is_arrest or (v.hr is not None and v.hr == 0):
        traces.append("ESI-1: Cardiac arrest / apnoea / pulseless presentation")
    if v.avpu == "U" or (v.gcs is not None and v.gcs <= 8):
        traces.append("ESI-1: Unresponsive (AVPU=U or GCS<=8) -> immediate airway protection")
    if v.rr is not None and v.rr <= 6:
        traces.append(f"ESI-1: Severe bradypnoea (RR {v.rr} <=6)")
    if v.spo2 is not None and v.spo2 < 85:
        traces.append(f"ESI-1: Critical hypoxia (SpO2 {v.spo2}% <85)")
    if v.sbp is not None and v.sbp <= 80:
        traces.append(f"ESI-1: Severe shock (SBP {v.sbp} <=80)")
    if v.sbp is not None and v.sbp <= 90 and (is_chest_pain or is_trauma or (v.hr is not None and v.hr >= 110)):
        traces.append(
            f"ESI-1: Cardiogenic/hemorrhagic shock criteria (SBP {v.sbp} <=90 with acute chest pain/trauma/tachycardia) [prototype rule, not clinically validated]"
        )

    bay_prep = build_bay_prep(atmist, existing_checked)

    if traces:
        return ESIResult(
            level=1,
            label="ESI 1 - Resuscitation",
            rule_trace=traces,
            bay_prep=bay_prep,
        )

    # ESI Level 2: High-risk situation, altered consciousness, or danger-zone vitals
    if is_chest_pain:
        traces.append("ESI-2: High-risk complaint (acute chest pain)")
    if is_stroke:
        traces.append("ESI-2: High-risk complaint (suspected stroke / FAST-positive)")
    if is_high_risk:
        traces.append("ESI-2: High-risk presentation")
    if v.avpu in ("C", "V", "P") or (v.gcs is not None and 9 <= v.gcs <= 14):
        traces.append(f"ESI-2: Altered mental status (AVPU={v.avpu}, GCS={v.gcs})")
    if v.sbp is not None and v.sbp <= 90:
        traces.append(f"ESI-2: Danger-zone hypotension (SBP {v.sbp} <=90)")
    if v.spo2 is not None and v.spo2 <= 91:
        traces.append(f"ESI-2: Danger-zone hypoxia (SpO2 {v.spo2}% <=91)")
    if v.rr is not None and v.rr >= 25:
        traces.append(f"ESI-2: Danger-zone tachypnoea (RR {v.rr} >=25)")
    if v.hr is not None and (hr_high := v.hr >= 131 or v.hr <= 40):
        _ = hr_high
        traces.append(f"ESI-2: Danger-zone heart rate (HR {v.hr})")
    if news2.total_score >= 7:
        traces.append(f"ESI-2: NEWS2 high clinical risk (score {news2.total_score} >=7)")

    if traces:
        return ESIResult(
            level=2,
            label="ESI 2 - Emergent",
            rule_trace=traces,
            bay_prep=bay_prep,
        )

    # ESI Level 3-5 by expected resources + danger-zone bump
    danger_bump = (
        news2.total_score >= 5
        or (v.spo2 is not None and v.spo2 <= 93)
        or (v.hr is not None and v.hr >= 111)
    )
    if danger_bump:
        traces.append(f"ESI-2: Bumped from ESI-3 due to danger-zone vitals / NEWS2 {news2.total_score}")
        return ESIResult(
            level=2,
            label="ESI 2 - Emergent",
            rule_trace=traces,
            bay_prep=bay_prep,
        )

    is_minor = _has_any(text, MINOR_TERMS) and not _has_any(text, NOT_MINOR_TERMS)
    if is_trauma or atmist.treatments or (atmist.injuries_findings and not is_minor):
        traces.append("ESI-3: Urgent care, >=2 expected resources (labs/imaging/IV)")
        return ESIResult(
            level=3,
            label="ESI 3 - Urgent",
            rule_trace=traces,
            bay_prep=bay_prep,
        )

    if not atmist.mechanism_or_complaint:
        # Nothing known about why they are coming: never label that "least urgent"
        traces.append("ESI-3 (provisional): complaint not given yet; ESI 4-5 only once it is known")
        return ESIResult(
            level=3,
            label="ESI 3 - Provisional",
            rule_trace=traces,
            bay_prep=bay_prep,
        )

    if not _has_any(text, ("refill", "checkup")):
        traces.append("ESI-4: Less urgent, 1 expected resource")
        return ESIResult(
            level=4,
            label="ESI 4 - Less Urgent",
            rule_trace=traces,
            bay_prep=bay_prep,
        )

    traces.append("ESI-5: Non-urgent, 0 expected resources")
    return ESIResult(
        level=5,
        label="ESI 5 - Non-Urgent",
        rule_trace=traces,
        bay_prep=bay_prep,
    )

