"""Records how much of each free-tier quota the app has used, from the providers' own response headers.

Groq sends its limits on every response:
  x-ratelimit-limit-requests / x-ratelimit-remaining-requests   requests per DAY
  x-ratelimit-limit-tokens   / x-ratelimit-remaining-tokens     tokens per MINUTE
  x-ratelimit-reset-requests / x-ratelimit-reset-tokens         time until each resets, e.g. "7.66s"
The app only records them; the test scripts read them to pace themselves and stop before the daily
quota the live demo needs is touched.
"""

import re
import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional


@dataclass
class ProviderUsage:
    calls: int = 0
    tokens: int = 0
    rate_limited: int = 0
    limit_requests_day: Optional[int] = None
    remaining_requests_day: Optional[int] = None
    limit_tokens_minute: Optional[int] = None
    remaining_tokens_minute: Optional[int] = None
    reset_tokens_sec: Optional[float] = None
    updated_at: float = field(default_factory=time.time)


USAGE: dict[str, ProviderUsage] = {}


def parse_duration(text: Optional[str]) -> Optional[float]:
    """'7.66s' -> 7.66, '1m2.5s' -> 62.5, '590ms' -> 0.59, '2h3m' -> 7380."""
    if not text:
        return None
    total, found = 0.0, False
    for value, unit in re.findall(r"([\d.]+)(ms|h|m|s)", text):
        found = True
        total += float(value) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]
    return total if found else None


def _int(headers: Mapping[str, str], name: str) -> Optional[int]:
    try:
        return int(float(headers[name]))
    except (KeyError, TypeError, ValueError):
        return None


def record(provider: str, headers: Optional[Mapping[str, Any]] = None, tokens: int = 0, status: int = 200) -> None:
    u = USAGE.setdefault(provider, ProviderUsage())
    u.calls += 1
    u.tokens += int(tokens or 0)
    if status == 429:
        u.rate_limited += 1
    h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    for attr, name in (
        ("limit_requests_day", "x-ratelimit-limit-requests"),
        ("remaining_requests_day", "x-ratelimit-remaining-requests"),
        ("limit_tokens_minute", "x-ratelimit-limit-tokens"),
        ("remaining_tokens_minute", "x-ratelimit-remaining-tokens"),
    ):
        val = _int(h, name)
        if val is not None:
            setattr(u, attr, val)
    reset = parse_duration(h.get("x-ratelimit-reset-tokens"))
    if reset is not None:
        u.reset_tokens_sec = reset
    u.updated_at = time.time()


def snapshot() -> dict[str, dict[str, Any]]:
    return {k: dict(vars(v)) for k, v in USAGE.items()}


def reset() -> None:
    USAGE.clear()
