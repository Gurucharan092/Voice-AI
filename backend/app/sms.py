"""<160-character 2G SMS fallback encoder and decoder."""

import re
from app.schema import ATMIST, Vitals

MAX_SMS_LENGTH = 160


def _slug(text: str, max_len: int = 20) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", text.strip().upper()).strip("_")
    return cleaned[:max_len] or "UNKNOWN"


CASE_REF_RE = re.compile(r"^#([A-Z0-9]{4,8})$")


def case_ref_token(case_id: str | None) -> str | None:
    """'GH-A1B2C3' -> '#A1B2C3' so the ER side can update the same case instead of creating a duplicate."""
    if not case_id:
        return None
    ref = re.sub(r"[^A-Z0-9]", "", case_id.upper().removeprefix("GH-"))
    return f"#{ref[:8]}" if len(ref) >= 4 else None


def extract_case_ref(packet: str) -> str | None:
    """Return the full case id ('GH-A1B2C3') carried in a packet, or None for a brand-new case."""
    for tok in packet.strip().split("|"):
        m = CASE_REF_RE.match(tok.strip())
        if m:
            return f"GH-{m.group(1)}"
    return None


def encode_sms_packet(atmist: ATMIST, esi_level: int, case_id: str | None = None) -> str:
    """Encode an ATMIST handover into a compact pipe-delimited <160-char SMS packet."""
    parts: list[str] = ["GH1"]

    sex = atmist.sex or "U"
    age = str(atmist.age) if atmist.age is not None else "?"
    parts.append(f"{sex}{age}")

    comp = _slug(atmist.mechanism_or_complaint or "HANDOVER", 18)
    if atmist.time_of_onset_min is not None:
        comp = f"{comp}_{atmist.time_of_onset_min}M"
    parts.append(comp)

    v = atmist.vitals
    if v.sbp is not None:
        bp_str = f"BP{v.sbp}/{v.dbp}" if v.dbp is not None else f"BP{v.sbp}"
        parts.append(bp_str)
    if v.hr is not None:
        parts.append(f"HR{v.hr}")
    if v.spo2 is not None:
        parts.append(f"SPO{v.spo2}")
    if v.rr is not None:
        parts.append(f"RR{v.rr}")
    if v.avpu is not None:
        parts.append(f"AVPU{v.avpu}")

    if atmist.treatments:
        tx = _slug(atmist.treatments[0], 14)
        parts.append(tx)

    parts.append(f"ESI{esi_level}")
    if atmist.eta_min is not None:
        parts.append(f"ETA{atmist.eta_min}M")

    ref = case_ref_token(case_id)
    if ref:
        parts.append(ref)

    packet = "|".join(parts)
    if len(packet) >= MAX_SMS_LENGTH:
        # Trim treatment / complaint length if needed to guarantee <160 chars
        parts[2] = _slug(atmist.mechanism_or_complaint or "CASE", 12)
        packet = "|".join(parts)
    if len(packet) >= MAX_SMS_LENGTH and ref:
        # Keep the case reference: cut the middle, never the tail token
        head = "|".join(parts[:-1])[: MAX_SMS_LENGTH - 2 - len(ref)].rstrip("|")
        packet = f"{head}|{ref}"
    if len(packet) >= MAX_SMS_LENGTH:
        packet = packet[: MAX_SMS_LENGTH - 1]
    return packet


def decode_sms_packet(packet: str) -> tuple[ATMIST, int | None]:
    """Decode a GH1|... SMS packet back into ATMIST + optional claimed ESI."""
    raw = packet.strip()
    tokens = [t.strip() for t in raw.split("|") if t.strip()]
    if not tokens or tokens[0] != "GH1":
        raise ValueError("Invalid SMS packet header: expected GH1|...")

    age = None
    sex = None
    complaint = None
    onset = None
    vitals = Vitals()
    treatments: list[str] = []
    eta = None
    claimed_esi = None

    for idx, tok in enumerate(tokens[1:], start=1):
        if idx == 1 and re.match(r"^[MFOU](?:\d+|\?)$", tok):
            if tok[0] in ("M", "F", "O"):
                sex = tok[0]
            if tok[1:].isdigit():
                age = int(tok[1:])
            continue

        if m := re.match(r"^BP(\d{2,3})(?:/(\d{2,3}))?$", tok):
            vitals.sbp = int(m.group(1))
            if m.group(2):
                vitals.dbp = int(m.group(2))
            continue

        if m := re.match(r"^HR(\d{2,3})$", tok):
            vitals.hr = int(m.group(1))
            continue

        if m := re.match(r"^SPO(\d{2,3})$", tok):
            vitals.spo2 = int(m.group(1))
            continue

        if m := re.match(r"^RR(\d{1,2})$", tok):
            vitals.rr = int(m.group(1))
            continue

        if m := re.match(r"^AVPU([ACVPU])$", tok):
            vitals.avpu = m.group(1)  # type: ignore[assignment]
            continue

        if CASE_REF_RE.match(tok):
            continue

        if m := re.match(r"^ESI([1-5])$", tok):
            claimed_esi = int(m.group(1))
            continue

        if m := re.match(r"^ETA(\d{1,3})M$", tok):
            eta = int(m.group(1))
            continue

        if idx == 2:
            onset_m = re.match(r"^(.+)_(\d{1,4})M$", tok)
            if onset_m:
                complaint = onset_m.group(1).replace("_", " ").lower()
                onset = int(onset_m.group(2))
            else:
                complaint = tok.replace("_", " ").lower()
            continue

        treatments.append(tok.replace("_", " ").lower())

    atmist = ATMIST(
        age=age,
        sex=sex,  # type: ignore[arg-type]
        time_of_onset_min=onset,
        mechanism_or_complaint=complaint,
        vitals=vitals,
        treatments=treatments,
        eta_min=eta,
        language_detected="en",
    )
    return atmist, claimed_esi

