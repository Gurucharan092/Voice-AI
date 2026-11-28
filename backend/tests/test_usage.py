"""Free-tier usage tracking read from provider headers."""

from app import usage


def test_parse_duration_formats():
    assert usage.parse_duration("7.66s") == 7.66
    assert usage.parse_duration("1m2.5s") == 62.5
    assert usage.parse_duration("590ms") == 0.59
    assert usage.parse_duration(None) is None


def test_record_reads_groq_headers():
    usage.reset()
    usage.record("groq_llm", {
        "x-ratelimit-limit-requests": "1000", "x-ratelimit-remaining-requests": "640",
        "x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "5100",
        "x-ratelimit-reset-tokens": "4.2s",
    }, tokens=1900)
    usage.record("groq_llm", {}, status=429)
    u = usage.USAGE["groq_llm"]
    assert (u.calls, u.tokens, u.rate_limited) == (2, 1900, 1)
    assert (u.limit_requests_day, u.remaining_requests_day) == (1000, 640)
    assert (u.limit_tokens_minute, u.remaining_tokens_minute, u.reset_tokens_sec) == (8000, 5100, 4.2)
    usage.reset()
