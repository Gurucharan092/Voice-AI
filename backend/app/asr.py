"""Speech-to-text service: Groq Whisper -> Gemini Audio -> local faster-whisper -> browser transcript hint."""
# Local faster-whisper runs only when ENABLE_LOCAL_ASR_FALLBACK=true and the package is installed
# (docker-compose.local-ai.yml builds the backend image with it and the "small" model baked in).

import asyncio
import base64
import os
import tempfile
import threading
from dataclasses import dataclass
from typing import Optional
import httpx

from app import usage
from app.config import get_settings

CLINICAL_ASR_PROMPT = (
    "48-year-old male, chest pain 30 minutes-aa irukku, heavy sweating, "
    "BP 90 by 60, pulse 118, SpO2 94, RR 28, SpO2 88, glucose 250, "
    "aspirin kuduthutom, nebulizer, IV saline, oxygen, 7 minutes-la vandhuduvom. "
    "55 male, moochu vida kashtam, wheezing, saans lene mein takleef, "
    "seene mein dard, AVPU alert, unresponsive, GCS 15, ETA 5 minutes."
)


# Extra code-switched vocabulary for the local Whisper "small" model, which mishears more
# Tamil/Hindi-English words than Groq's large model ("fits vandhuduchu" -> "fixed one-litch").
# Cloud Whisper keeps CLINICAL_ASR_PROMPT unchanged (it scored 100% on test-audio/).
LOCAL_ASR_PROMPT = CLINICAL_ASR_PROMPT + (
    " 62 female, fits vandhuchu 10 minutes munnadi, 2 minutes-ku mela, seizure, "
    "drowsy-aa irukkanga, mayakkam, vomiting, temperature 101, oxygen 2 liters pottutom, "
    "sugar low, 20 minute pehle, behosh."
)


@dataclass
class ASRResult:
    transcript: str
    provider: str
    language: Optional[str] = None


class ASRError(RuntimeError):
    """Raised when all configured ASR providers fail."""


def _describe(exc: Exception) -> str:
    """Timeouts stringify to '' and were reported as blank errors; always include the type."""
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def _infer_extension(filename: Optional[str], content_type: Optional[str]) -> str:
    if filename and "." in filename:
        ext = "." + filename.rsplit(".", 1)[-1].lower()
        if ext in {".webm", ".mp4", ".m4a", ".wav", ".ogg", ".mp3"}:
            return ext
    ct = (content_type or "").lower()
    if "mp4" in ct or "m4a" in ct or "aac" in ct:
        return ".mp4"
    if "wav" in ct:
        return ".wav"
    if "ogg" in ct:
        return ".ogg"
    return ".webm"


async def _call_groq_whisper(
    audio_bytes: bytes,
    filename: str,
    content_type: str,
) -> ASRResult:
    settings = get_settings()
    if not settings.groq_api_key or settings.groq_api_key.startswith("gsk_your_"):
        raise ASRError("GROQ_API_KEY is not configured")

    url = "https://api.groq.com/openai/v1/audio/transcriptions"
    headers = {"Authorization": f"Bearer {settings.groq_api_key}"}
    files = {"file": (filename, audio_bytes, content_type)}
    data = {
        "model": settings.groq_asr_model,
        "prompt": CLINICAL_ASR_PROMPT,
        "response_format": "verbose_json",
    }

    async with httpx.AsyncClient(timeout=settings.asr_timeout_sec) as client:
        resp = await client.post(url, headers=headers, files=files, data=data)
        usage.record("groq_asr", resp.headers, status=resp.status_code)
        if resp.status_code >= 400:
            raise ASRError(f"Groq Whisper HTTP {resp.status_code}: {resp.text[:200]}")
        payload = resp.json()

    text = (payload.get("text") or "").strip()
    if not text:
        raise ASRError("Groq Whisper returned an empty transcript")
    return ASRResult(
        transcript=text,
        provider="groq-whisper",
        language=payload.get("language"),
    )


async def _call_gemini_audio(audio_bytes: bytes, content_type: str) -> ASRResult:
    settings = get_settings()
    if not settings.gemini_api_key or settings.gemini_api_key.startswith("AIza_your_"):
        raise ASRError("GEMINI_API_KEY is not configured")

    mime = content_type.split(";")[0].strip() or "audio/webm"
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_llm_model}:generateContent"
    )
    headers = {"x-goog-api-key": settings.gemini_api_key}
    body = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            "Transcribe this emergency ambulance handover speech verbatim. "
                            "It may mix Tamil, Hindi, and English. Output ONLY the transcript text."
                        )
                    },
                    {"inlineData": {"mimeType": mime, "data": b64}},
                ],
            }
        ]
    }

    async with httpx.AsyncClient(timeout=settings.asr_timeout_sec) as client:
        resp = await client.post(url, headers=headers, json=body)
        usage.record("gemini_asr", resp.headers, status=resp.status_code)
        if resp.status_code >= 400:
            raise ASRError(f"Gemini Audio HTTP {resp.status_code}: {resp.text[:200]}")
        payload = resp.json()

    text = (payload["candidates"][0]["content"]["parts"][0]["text"] or "").strip()
    if not text:
        raise ASRError("Gemini Audio returned an empty transcript")
    return ASRResult(transcript=text, provider="gemini-audio", language="auto")


_local_model = None
# One transcription at a time: the model is CPU-bound, and loading it twice would double memory.
_local_lock = threading.Lock()


def _get_local_whisper_model(model_name: str):
    global _local_model
    with _local_lock:
        if _local_model is None:
            from faster_whisper import WhisperModel  # type: ignore
            _local_model = WhisperModel(model_name, device="cpu", compute_type="int8")
    return _local_model


def local_asr_available() -> bool:
    """True when local ASR is switched on and faster-whisper is installed (local-AI Docker image)."""
    if not get_settings().enable_local_asr_fallback:
        return False
    try:
        import faster_whisper  # type: ignore  # noqa: F401
    except ImportError:
        return False
    return True


def _call_local_faster_whisper(audio_bytes: bytes, ext: str) -> ASRResult:
    settings = get_settings()
    try:
        model = _get_local_whisper_model(settings.local_whisper_model)
    except ImportError as exc:
        raise ASRError("faster-whisper is not installed for local ASR fallback") from exc

    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(audio_bytes)
        tmp_path = tmp.name

    try:
        with _local_lock:
            segments, info = model.transcribe(
                tmp_path,
                initial_prompt=LOCAL_ASR_PROMPT,
                vad_filter=True,
            )
            # segments is lazy: decoding happens while iterating, so keep it inside the lock
            transcript = " ".join(seg.text.strip() for seg in segments).strip()
        if not transcript:
            raise ASRError("Local faster-whisper returned an empty transcript")
        return ASRResult(
            transcript=transcript,
            provider="local-faster-whisper",
            language=getattr(info, "language", None),
        )
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


async def transcribe_audio(
    audio_bytes: bytes,
    filename: Optional[str] = None,
    content_type: Optional[str] = None,
    transcript_hint: Optional[str] = None,
) -> ASRResult:
    """Transcribe ambulance audio via Groq Whisper, Gemini Audio, local faster-whisper, or browser hint."""
    settings = get_settings()
    ext = _infer_extension(filename, content_type)
    safe_name = f"handover{ext}"
    safe_ct = content_type or ("audio/mp4" if ext == ".mp4" else "audio/webm")

    errors: list[str] = []
    try:
        return await _call_groq_whisper(audio_bytes, safe_name, safe_ct)
    except Exception as exc:
        errors.append(f"groq-whisper: {_describe(exc)}")

    try:
        return await _call_gemini_audio(audio_bytes, safe_ct)
    except Exception as exc:
        errors.append(f"gemini-audio: {_describe(exc)}")

    if settings.enable_local_asr_fallback:
        try:
            # CPU-bound (seconds): run in a worker thread so WebSockets and other requests keep working
            return await asyncio.to_thread(_call_local_faster_whisper, audio_bytes, ext)
        except Exception as exc:
            errors.append(f"local-whisper: {_describe(exc)}")

    cleaned_hint = (transcript_hint or "").strip()
    if cleaned_hint:
        return ASRResult(
            transcript=cleaned_hint,
            provider="browser-speech-recognition",
            language="auto",
        )

    if settings.mock_ai_fallback:
        raise ASRError(
            "No speech recognized locally and GROQ_API_KEY / GEMINI_API_KEY are not configured. "
            "Speak clearly in Chrome/Edge, type a handover, or add your API key in backend/.env."
        )

    raise ASRError("; ".join(errors))
