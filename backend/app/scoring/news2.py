"""Deterministic NEWS2 lookup engine. Never delegates scoring to an LLM."""

from typing import Optional
from app.schema import NEWS2Result, ParameterScore, Vitals


def score_resp_rate(rr: Optional[int]) -> ParameterScore:
    if rr is None:
        return ParameterScore(parameter="Resp. rate", value=None, score=None, band="missing", rule="Resp. rate not recorded")
    if rr <= 8:
        return ParameterScore(parameter="Resp. rate", value=rr, score=3, band="<=8", rule=f"RR {rr} <=8 -> 3 points")
    if 9 <= rr <= 11:
        return ParameterScore(parameter="Resp. rate", value=rr, score=1, band="9-11", rule=f"RR {rr} in 9-11 -> 1 point")
    if 12 <= rr <= 20:
        return ParameterScore(parameter="Resp. rate", value=rr, score=0, band="12-20", rule=f"RR {rr} in 12-20 -> 0 points")
    if 21 <= rr <= 24:
        return ParameterScore(parameter="Resp. rate", value=rr, score=2, band="21-24", rule=f"RR {rr} in 21-24 -> 2 points")
    return ParameterScore(parameter="Resp. rate", value=rr, score=3, band=">=25", rule=f"RR {rr} >=25 -> 3 points")


def score_spo2(spo2: Optional[int]) -> ParameterScore:
    if spo2 is None:
        return ParameterScore(parameter="SpO2", value=None, score=None, band="missing", rule="SpO2 not recorded")
    if spo2 <= 91:
        return ParameterScore(parameter="SpO2", value=spo2, score=3, band="<=91", rule=f"SpO2 {spo2}% <=91 -> 3 points")
    if 92 <= spo2 <= 93:
        return ParameterScore(parameter="SpO2", value=spo2, score=2, band="92-93", rule=f"SpO2 {spo2}% in 92-93 -> 2 points")
    if 94 <= spo2 <= 95:
        return ParameterScore(parameter="SpO2", value=spo2, score=1, band="94-95", rule=f"SpO2 {spo2}% in 94-95 -> 1 point")
    return ParameterScore(parameter="SpO2", value=spo2, score=0, band=">=96", rule=f"SpO2 {spo2}% >=96 -> 0 points")


def score_on_oxygen(on_oxygen: Optional[bool]) -> ParameterScore:
    if on_oxygen is None:
        return ParameterScore(parameter="On oxygen", value=None, score=None, band="missing", rule="Oxygen status not recorded")
    if on_oxygen:
        return ParameterScore(parameter="On oxygen", value=True, score=2, band="yes", rule="On supplemental O2 -> 2 points")
    return ParameterScore(parameter="On oxygen", value=False, score=0, band="no", rule="Room air -> 0 points")


def score_sbp(sbp: Optional[int]) -> ParameterScore:
    if sbp is None:
        return ParameterScore(parameter="Systolic BP", value=None, score=None, band="missing", rule="SBP not recorded")
    if sbp <= 90:
        return ParameterScore(parameter="Systolic BP", value=sbp, score=3, band="<=90", rule=f"SBP {sbp} <=90 -> 3 points")
    if 91 <= sbp <= 100:
        return ParameterScore(parameter="Systolic BP", value=sbp, score=2, band="91-100", rule=f"SBP {sbp} in 91-100 -> 2 points")
    if 101 <= sbp <= 110:
        return ParameterScore(parameter="Systolic BP", value=sbp, score=1, band="101-110", rule=f"SBP {sbp} in 101-110 -> 1 point")
    if 111 <= sbp <= 219:
        return ParameterScore(parameter="Systolic BP", value=sbp, score=0, band="111-219", rule=f"SBP {sbp} in 111-219 -> 0 points")
    return ParameterScore(parameter="Systolic BP", value=sbp, score=3, band=">=220", rule=f"SBP {sbp} >=220 -> 3 points")


def score_hr(hr: Optional[int]) -> ParameterScore:
    if hr is None:
        return ParameterScore(parameter="Pulse", value=None, score=None, band="missing", rule="Pulse not recorded")
    if hr <= 40:
        return ParameterScore(parameter="Pulse", value=hr, score=3, band="<=40", rule=f"HR {hr} <=40 -> 3 points")
    if 41 <= hr <= 50:
        return ParameterScore(parameter="Pulse", value=hr, score=1, band="41-50", rule=f"HR {hr} in 41-50 -> 1 point")
    if 51 <= hr <= 90:
        return ParameterScore(parameter="Pulse", value=hr, score=0, band="51-90", rule=f"HR {hr} in 51-90 -> 0 points")
    if 91 <= hr <= 110:
        return ParameterScore(parameter="Pulse", value=hr, score=1, band="91-110", rule=f"HR {hr} in 91-110 -> 1 point")
    if 111 <= hr <= 130:
        return ParameterScore(parameter="Pulse", value=hr, score=2, band="111-130", rule=f"HR {hr} in 111-130 -> 2 points")
    return ParameterScore(parameter="Pulse", value=hr, score=3, band=">=131", rule=f"HR {hr} >=131 -> 3 points")


def score_consciousness(avpu: Optional[str]) -> ParameterScore:
    if avpu is None:
        return ParameterScore(parameter="Consciousness", value=None, score=None, band="missing", rule="AVPU not recorded")
    norm = avpu.strip().upper()
    if norm == "A":
        return ParameterScore(parameter="Consciousness", value="A", score=0, band="Alert", rule="AVPU Alert -> 0 points")
    return ParameterScore(parameter="Consciousness", value=norm, score=3, band="C/V/P/U", rule=f"AVPU {norm} (non-Alert) -> 3 points")


def score_temperature(temp_c: Optional[float]) -> ParameterScore:
    if temp_c is None:
        return ParameterScore(parameter="Temperature", value=None, score=None, band="missing", rule="Temperature not recorded")
    if temp_c <= 35.0:
        return ParameterScore(parameter="Temperature", value=temp_c, score=3, band="<=35.0", rule=f"Temp {temp_c}C <=35.0 -> 3 points")
    if 35.1 <= temp_c <= 36.0:
        return ParameterScore(parameter="Temperature", value=temp_c, score=1, band="35.1-36.0", rule=f"Temp {temp_c}C in 35.1-36.0 -> 1 point")
    if 36.1 <= temp_c <= 38.0:
        return ParameterScore(parameter="Temperature", value=temp_c, score=0, band="36.1-38.0", rule=f"Temp {temp_c}C in 36.1-38.0 -> 0 points")
    if 38.1 <= temp_c <= 39.0:
        return ParameterScore(parameter="Temperature", value=temp_c, score=1, band="38.1-39.0", rule=f"Temp {temp_c}C in 38.1-39.0 -> 1 point")
    return ParameterScore(parameter="Temperature", value=temp_c, score=2, band=">=39.1", rule=f"Temp {temp_c}C >=39.1 -> 2 points")


def compute_news2(vitals: Vitals) -> NEWS2Result:
    """Compute partial or complete NEWS2 score from Vitals."""
    items = [
        score_resp_rate(vitals.rr),
        score_spo2(vitals.spo2),
        score_on_oxygen(vitals.on_oxygen),
        score_sbp(vitals.sbp),
        score_hr(vitals.hr),
        score_consciousness(vitals.avpu),
        score_temperature(vitals.temp_c),
    ]

    missing = [item.parameter for item in items if item.score is None]
    scored_values = [item.score for item in items if item.score is not None]
    total = sum(scored_values)
    any_single_three = any(s == 3 for s in scored_values)

    if total >= 7:
        risk_band = "high"
    elif 5 <= total <= 6:
        risk_band = "medium"
    elif any_single_three:
        risk_band = "low-medium"
    else:
        risk_band = "low"

    return NEWS2Result(
        total_score=total,
        risk_band=risk_band,
        is_partial=len(missing) > 0,
        missing_parameters=missing,
        parameter_scores=items,
        any_single_three=any_single_three,
    )

