"""Generate the follow-up question audio clips into frontend/public/prompts/<lang>/<question_id>.mp3.

Uses Microsoft Edge's free neural voices through the `edge-tts` package (needs internet, no API key):
    pip install edge-tts
    python scripts/generate_prompt_audio.py            # all languages
    python scripts/generate_prompt_audio.py --lang ta  # one language

Pre-generated clips play instantly and sound the same on every phone, instead of depending on whether
the phone has a Tamil or Hindi voice installed.
"""

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.followup import PROMPTS  # noqa: E402

OUT_DIR = BACKEND_ROOT.parent / "frontend" / "public" / "prompts"

VOICES = {
    "ta": "ta-IN-PallaviNeural",
    "hi": "hi-IN-SwaraNeural",
    "en": "en-IN-NeerjaNeural",
}


async def generate(langs: list[str], rate: str) -> None:
    try:
        import edge_tts  # type: ignore
    except ImportError:
        sys.exit("edge-tts is not installed. Run: pip install edge-tts")

    made = 0
    for qid, by_lang in PROMPTS.items():
        for lang in langs:
            text = by_lang[lang]
            out = OUT_DIR / lang / f"{qid}.mp3"
            out.parent.mkdir(parents=True, exist_ok=True)
            for attempt in range(1, 6):
                try:
                    await edge_tts.Communicate(text, VOICES[lang], rate=rate).save(str(out))
                    if out.stat().st_size >= 2000:
                        break
                    raise RuntimeError("empty audio")
                except Exception:
                    out.unlink(missing_ok=True)
                    if attempt == 5:
                        raise
                    await asyncio.sleep(3 * attempt)
            await asyncio.sleep(0.5)
            made += 1
            print(f"  {out.relative_to(BACKEND_ROOT.parent)}  <- {text}")
    print(f"Generated {made} clips in {OUT_DIR}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lang", choices=sorted(VOICES), action="append", help="language(s) to generate")
    parser.add_argument("--rate", default="+0%", help="speaking rate, e.g. +10%% for faster")
    args = parser.parse_args()
    asyncio.run(generate(args.lang or list(VOICES), args.rate))


if __name__ == "__main__":
    main()
