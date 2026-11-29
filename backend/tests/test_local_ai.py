"""Local AI mode (docker-compose.local-ai.yml): Ollama extraction and faster-whisper speech-to-text,
with no API keys and no network access in these tests."""

import json
import threading
from unittest.mock import patch

import httpx
import pytest

from app import asr
from app.asr import transcribe_audio
from app.config import get_settings
from app.extract import extract_atmist, validate_and_sanitize_atmist
import app.main as main_module

TRANSCRIPT = "58 year old male, chest pain since 30 minutes, BP 90 by 60, pulse 120, SpO2 91, ETA 10 minutes"
# Compact output the way a small local model writes it: only stated fields, "male" instead of "M"
OLLAMA_JSON = json.dumps({
    "age": 58, "sex": "male", "time_of_onset_min": 30, "mechanism_or_complaint": "chest pain",
    "vitals": {"sbp": 90, "dbp": 60, "hr": 120, "spo2": 91}, "eta_min": 10, "language_detected": "en",
})


def _resp(url: str, payload: dict, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=payload, request=httpx.Request("POST", url))


@pytest.fixture
def local_ai(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:3b")
    monkeypatch.setenv("MOCK_AI_FALLBACK", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_ollama_extracts_when_no_cloud_keys(local_ai):
    calls = []

    async def fake_post(self, url, **kw):
        calls.append((url, kw))
        return _resp(url, {"choices": [{"message": {"content": OLLAMA_JSON}}]})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist(TRANSCRIPT)

    assert len(calls) == 1, "no cloud call is made without keys"
    url, kw = calls[0]
    assert url == "http://ollama:11434/v1/chat/completions"
    assert "headers" not in kw or "Authorization" not in (kw.get("headers") or {})
    assert kw["json"]["model"] == "qwen2.5:3b"
    assert kw["json"]["response_format"] == {"type": "json_object"}
    assert "omit null fields" in kw["json"]["messages"][1]["content"]
    assert out.provider == "ollama:qwen2.5:3b"
    assert out.atmist.sex == "M"
    assert (out.atmist.vitals.sbp, out.atmist.vitals.dbp, out.atmist.vitals.hr) == (90, 60, 120)
    assert out.atmist.eta_min == 10
    assert out.atmist.injuries_findings == []


@pytest.mark.asyncio
async def test_ollama_failure_falls_back_to_rule_based(local_ai):
    async def fake_post(self, url, **kw):
        raise httpx.ConnectError("ollama not running")

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist(TRANSCRIPT)

    assert out.provider == "mock-rule-fallback"
    assert out.atmist.vitals.hr == 120


@pytest.mark.asyncio
async def test_ollama_digits_are_still_verified_against_the_transcript(local_ai):
    hallucinated = json.dumps({"vitals": {"hr": 120, "spo2": 97}})

    async def fake_post(self, url, **kw):
        return _resp(url, {"choices": [{"message": {"content": hallucinated}}]})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist(TRANSCRIPT)

    assert out.atmist.vitals.hr == 120
    assert out.atmist.vitals.spo2 is None, "97 was never said, so it must be dropped"


@pytest.mark.asyncio
async def test_ollama_not_called_when_not_configured(monkeypatch):
    for key in ("GROQ_API_KEY", "GEMINI_API_KEY", "OLLAMA_BASE_URL"):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("MOCK_AI_FALLBACK", "true")
    get_settings.cache_clear()

    async def fake_post(self, url, **kw):
        raise AssertionError(f"unexpected network call to {url}")

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist(TRANSCRIPT)
    assert out.provider == "mock-rule-fallback"


def test_validator_accepts_small_model_formatting():
    atmist, flags = validate_and_sanitize_atmist(
        {"sex": "Female", "injuries_findings": "sweating", "allergies": "none"}, "female sweating no allergies"
    )
    assert atmist.sex == "F"
    assert atmist.injuries_findings == ["sweating"]
    assert atmist.allergies == ["none"]
    assert not any(f.reason == "Partial schema recovery" for f in flags)


@pytest.mark.asyncio
async def test_local_whisper_runs_off_the_event_loop(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ENABLE_LOCAL_ASR_FALLBACK", "true")
    get_settings.cache_clear()
    seen_threads = []

    def fake_local(audio_bytes, ext):
        seen_threads.append(threading.current_thread() is threading.main_thread())
        return asr.ASRResult(transcript="BP 90 by 60", provider="local-faster-whisper", language="en")

    monkeypatch.setattr(asr, "_call_local_faster_whisper", fake_local)
    result = await transcribe_audio(b"x" * 100, "a.webm", "audio/webm", transcript_hint="browser text")

    assert result.provider == "local-faster-whisper", "local Whisper is preferred over the browser hint"
    assert seen_threads == [False], "transcription must run in a worker thread"
    get_settings.cache_clear()


def test_health_reports_local_ai(local_ai, monkeypatch):
    monkeypatch.setattr(main_module, "local_asr_available", lambda: True)
    body = main_module.health()
    assert body["local_llm"] is True
    assert body["local_llm_model"] == "qwen2.5:3b"
    assert body["local_asr"] is True


def test_health_without_local_ai(monkeypatch):
    for key in ("OLLAMA_BASE_URL", "ENABLE_LOCAL_ASR_FALLBACK"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OLLAMA_BASE_URL", "")
    monkeypatch.setenv("ENABLE_LOCAL_ASR_FALLBACK", "false")
    get_settings.cache_clear()
    body = main_module.health()
    assert body["local_llm"] is False
    assert body["local_asr"] is False
    assert body["local_llm_model"] is None


def test_postgres_urls_use_the_installed_psycopg2_driver(monkeypatch):
    import app.db as db_module

    for url in ("postgresql://u:p@db:5432/x", "postgres://u:p@db:5432/x"):
        monkeypatch.setenv("DATABASE_URL", url)
        get_settings.cache_clear()
        db_module._engine = None
        try:
            assert db_module.get_engine().url.drivername == "postgresql+psycopg2"
        finally:
            db_module._engine = None
    get_settings.cache_clear()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer,question_id,check",
    [
        ("Alert", "ask_avpu", lambda a: a.vitals.avpu == "A"),
        ("Twenty four", "ask_rr", lambda a: a.vitals.rr == 24),
        ("No", "ask_allergies", lambda a: a.allergies == ["none"]),
        ("10 minutes", "ask_eta", lambda a: a.eta_min == 10),
    ],
)
async def test_followup_answer_filled_when_model_returns_nothing(local_ai, answer, question_id, check):
    async def fake_post(self, url, **kw):
        return _resp(url, {"choices": [{"message": {"content": "{}"}}]})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist(answer, question_id=question_id)

    assert out.provider == "ollama:qwen2.5:3b"
    assert check(out.atmist)


@pytest.mark.asyncio
async def test_model_answer_is_kept_when_it_filled_the_field(local_ai):
    async def fake_post(self, url, **kw):
        return _resp(url, {"choices": [{"message": {"content": json.dumps({"vitals": {"avpu": "V"}})}}]})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist("responds to voice only", question_id="ask_avpu")
    assert out.atmist.vitals.avpu == "V"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer,question_id,model_json",
    [
        # Exact outputs qwen2.5:3b gave on an M2 (audit_logs, 30 Nov)
        ("alert.", "ask_avpu", {"avpu": "A", "sex": "M"}),
        ("24.", "ask_rr", {"age": 24, "sex": "M", "allergies": ["none"]}),
    ],
)
async def test_real_qwen_followup_outputs(local_ai, answer, question_id, model_json):
    async def fake_post(self, url, **kw):
        return _resp(url, {"choices": [{"message": {"content": json.dumps(model_json)}}]})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist(answer, question_id=question_id)

    if question_id == "ask_avpu":
        assert out.atmist.vitals.avpu == "A"
    else:
        assert out.atmist.vitals.rr == 24
        assert out.atmist.age is None, "24 was the breathing rate, not the age"
        assert out.atmist.allergies is None, "allergies were never asked or answered"
    assert out.atmist.sex is None


@pytest.mark.asyncio
async def test_local_followup_flow_end_to_end(local_ai):
    """Initial handover then the three follow-ups, with the qwen outputs seen on the M2."""
    from app.pipeline import process_followup_answer, process_new_handover

    replies = iter([
        {"age": 58, "sex": "M", "mechanism_or_complaint": "chest pain", "time_of_onset_min": 30,
         "vitals": {"sbp": 90, "dbp": 60, "hr": 120, "spo2": 91}, "eta_min": 10},
        {"avpu": "A", "sex": "M"},
        {"age": 24, "sex": "M", "allergies": ["none"]},
        {},
    ])

    async def fake_post(self, url, **kw):
        return _resp(url, {"choices": [{"message": {"content": json.dumps(next(replies))}}]})

    audio = b"x" * 100
    with patch.object(httpx.AsyncClient, "post", new=fake_post), \
         patch.object(asr, "_call_groq_whisper", side_effect=asr.ASRError("no key")), \
         patch.object(asr, "_call_gemini_audio", side_effect=asr.ASRError("no key")):
        case = await process_new_handover(audio, "a.webm", "audio/webm", transcript_hint=TRANSCRIPT)
        asked = []
        for answer in ("alert.", "24.", "No"):
            asked.append(case.followup.question_id)
            case = await process_followup_answer(case.id, audio, "a.webm", "audio/webm", transcript_hint=answer)

    assert asked == ["ask_avpu", "ask_rr", "ask_allergies"]
    assert case.atmist.age == 58
    assert case.atmist.vitals.avpu == "A" and case.atmist.vitals.rr == 24
    assert case.atmist.allergies == ["none"]
    assert case.followup is None


@pytest.mark.asyncio
@pytest.mark.parametrize("model_json", [{}, {"allergies": ["paracetamol"]}, {"treatments": ["paracetamol"]}])
async def test_allergy_answer_is_never_a_treatment(local_ai, model_json):
    async def fake_post(self, url, **kw):
        return _resp(url, {"choices": [{"message": {"content": json.dumps(model_json)}}]})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await extract_atmist("paracetamol", question_id="ask_allergies")
    assert out.atmist.allergies == ["paracetamol"]
    assert out.atmist.treatments == []


def test_rule_parser_keeps_allergen_out_of_treatments():
    from app.extract import _rule_based_fallback_parse, normalize_transcript

    parsed = _rule_based_fallback_parse(normalize_transcript("allergic to paracetamol, aspirin given"))
    assert parsed.allergies == ["paracetamol"]
    assert parsed.treatments == ["aspirin"]


@pytest.mark.parametrize(
    "transcript,expected",
    [
        # Spoken on the M2: "temp 102, oxygen 4 liters pottutom, 15 minutes munnadi, drowsy-aa"
        ("temperature 102, pulse 130, oxygen 4 litters-a-potatom", {"temp_c": 38.9, "on_oxygen": True}),
        ("temp 102, oxygen 4 liters pottutom", {"temp_c": 38.9, "on_oxygen": True}),
        ("temp 38.5, on O2 2 lpm", {"temp_c": 38.5, "on_oxygen": True}),
    ],
)
def test_temperature_and_oxygen_flow(transcript, expected):
    from app.extract import _rule_based_fallback_parse, normalize_transcript

    normalized = normalize_transcript(transcript)
    atmist, _ = validate_and_sanitize_atmist(_rule_based_fallback_parse(normalized).model_dump(), normalized)
    assert atmist.vitals.temp_c == expected["temp_c"]
    assert atmist.vitals.on_oxygen is expected["on_oxygen"]


def test_tamil_seizure_handover_when_heard_correctly():
    from app.extract import _rule_based_fallback_parse, normalize_transcript

    t = ("14 boy, fits vandhuduchu 15 minutes munnadi, 3 minutes-ku mela irundhuchu, ippo drowsy-aa irukkan, "
         "temp 102, pulse 130, RR 26, SpO2 92, oxygen 4 liters pottutom, 4 minutes-la vandhuduvom.")
    normalized = normalize_transcript(t)
    a, _ = validate_and_sanitize_atmist(_rule_based_fallback_parse(normalized).model_dump(), normalized)
    assert (a.age, a.sex, a.mechanism_or_complaint) == (14, "M", "seizure")
    assert a.time_of_onset_min == 15 and a.eta_min == 4
    v = a.vitals
    assert (v.temp_c, v.hr, v.rr, v.spo2, v.on_oxygen, v.avpu) == (38.9, 130, 26, 92, True, "V")


def test_temperature_digit_check_still_blocks_invented_values():
    atmist, flags = validate_and_sanitize_atmist({"vitals": {"temp_c": 39.4}}, "temp 101 pulse 90")
    assert atmist.vitals.temp_c is None, "101 F is 38.3 C, so 39.4 was not said"
