"""Turns an SMS forwarded by an Android gateway phone into a GoldenHour packet.

The ambulance has no data, so it sends the <160-char GH1|... packet as an SMS. A phone at the ER
receives it and an SMS-forwarder app posts it to /api/sms/webhook. Forwarder apps all send different
shapes (JSON with "text" or "message" or "body", form fields, or plain text), so this module looks for
the packet anywhere in what arrived and ignores every other SMS (OTPs, adverts, personal messages).
"""

import hashlib
import hmac
import json
import re
import time
from typing import Any, Optional
from urllib.parse import parse_qs

# Characters the encoders produce: upper-case letters, digits, _ / ? # and the | separator
PACKET_RE = re.compile(r"GH1\|[A-Za-z0-9_/?#|.\-]+")
SENDER_KEYS = ("from", "sender", "phone", "phoneNumber", "number", "address", "originator")

_recent: dict[str, float] = {}
DEDUPE_SECONDS = 600  # forwarder apps retry; the same packet within 10 min is processed once


def _strings(value: Any) -> list[str]:
    """Every string inside a JSON value, depth-first."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def parse_body(raw: bytes, content_type: str) -> tuple[list[str], Optional[str]]:
    """Return (all text found in the request, sender if the app sent one)."""
    text = raw.decode("utf-8", errors="replace").strip()
    ctype = (content_type or "").lower()
    data: Any = None
    if "json" in ctype or text.startswith(("{", "[")):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = None
    elif "form" in ctype:
        data = {k: v[0] if len(v) == 1 else v for k, v in parse_qs(text).items()}
    if data is None:
        return [text], None
    sender = None
    if isinstance(data, dict):
        for key in SENDER_KEYS:
            if isinstance(data.get(key), str):
                sender = data[key]
                break
    return _strings(data), sender


def find_packet(texts: list[str]) -> Optional[str]:
    for t in texts:
        m = PACKET_RE.search(re.sub(r"\s+", "", t))  # some phones break long SMS with spaces or newlines
        if m:
            return m.group(0).rstrip("|.")
    return None


def token_ok(given: Optional[str], expected: str) -> bool:
    return bool(expected) and bool(given) and hmac.compare_digest(given.encode(), expected.encode())


def is_duplicate(packet: str, now: Optional[float] = None) -> bool:
    now = time.time() if now is None else now
    for key, seen in list(_recent.items()):
        if now - seen > DEDUPE_SECONDS:
            _recent.pop(key, None)
    key = hashlib.sha1(packet.encode()).hexdigest()
    if key in _recent:
        return True
    _recent[key] = now
    return False


def mask_sender(sender: Optional[str]) -> Optional[str]:
    """Keep only the last 4 digits of the sending number in logs and responses."""
    if not sender:
        return None
    digits = re.sub(r"\D", "", sender)
    return f"…{digits[-4:]}" if len(digits) >= 4 else "…"
