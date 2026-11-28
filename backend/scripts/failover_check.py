"""Check that each fallback actually takes over, without touching your .env file.

    python scripts/failover_check.py
    python scripts/failover_check.py --clip ../test-audio/clips/TA-01.mp3   # also checks speech-to-text

Scenarios (keys are hidden from the app for the scenario only):
  1. normal                 -> Groq for speech-to-text and extraction
  2. Groq key missing       -> Gemini takes over both
  3. both keys missing      -> a clear error (mock fallback off), never invented data
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings  # noqa: E402

SAMPLE = ("48-year-old male, severe chest pain 30 minutes-aa irukku, heavy sweating, BP 90 by 60, "
          "pulse 118, SpO2 94, aspirin kuduthutom, 7 minutes-la vandhuduvom.")


async def scenario(name: str, env: dict[str, str], clip: Path | None) -> bool:
    from app.asr import transcribe_audio
    from app.extract import extract_atmist

    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    get_settings.cache_clear()
    try:
        transcript, asr_provider = SAMPLE, "text"
        if clip:
            asr = await transcribe_audio(clip.read_bytes(), filename=clip.name)
            transcript, asr_provider = asr.transcript, asr.provider
        out = await extract_atmist(transcript)
        v = out.atmist.vitals
        print(f"[{name}] OK  asr={asr_provider}  llm={out.provider}  BP {v.sbp}/{v.dbp} HR {v.hr} SpO2 {v.spo2}")
        return True
    except Exception as exc:
        print(f"[{name}] ERROR  {str(exc)[:200]}")
        return False
    finally:
        for k, val in saved.items():
            if val is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = val
        get_settings.cache_clear()


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clip", type=Path)
    args = parser.parse_args()

    base = {"MOCK_AI_FALLBACK": "false"}
    ok1 = await scenario("1 normal", base, args.clip)
    ok2 = await scenario("2 no Groq key", {**base, "GROQ_API_KEY": ""}, args.clip)
    ok3 = await scenario("3 no keys", {**base, "GROQ_API_KEY": "", "GEMINI_API_KEY": ""}, args.clip)
    print()
    print("PASS" if ok1 and ok2 and not ok3 else "CHECK THE LINES ABOVE",
          "- expected: 1 OK, 2 OK via Gemini, 3 ERROR")


if __name__ == "__main__":
    asyncio.run(main())
