"""Make spoken test clips for every case in test-audio/cases.json -> test-audio/clips/<id>.mp3.

Synthetic voices are a quick stand-in so the audio eval can run tonight. Your own recordings are the
real test: record yourselves reading the transcripts (Voice Memos is fine) and save them as
test-audio/clips/<id>.m4a. A recorded clip is never overwritten unless you pass --overwrite.

    pip install edge-tts
    python scripts/generate_test_audio.py
    python scripts/generate_test_audio.py --only TA-01 HI-01
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CASES = REPO_ROOT / "test-audio" / "cases.json"
CLIPS = REPO_ROOT / "test-audio" / "clips"

# Transcripts are written in English letters (Tanglish / Hinglish), so Indian-English neural voices
# read them most naturally. Alternate a male and a female voice so the set is not one speaker.
VOICES = ["en-IN-PrabhatNeural", "en-IN-NeerjaNeural"]
RECORDED_EXTS = (".m4a", ".wav", ".webm", ".mp4", ".ogg")
MIN_BYTES = 2000  # smaller files are failed downloads and get regenerated


async def synthesize(edge_tts, text: str, voice: str, rate: str, out: Path, attempts: int = 5) -> None:
    """The free Edge voice service sometimes returns no audio when called quickly in a row:
    write to a temp file, retry with a growing pause, and only then put the clip in place."""
    tmp = out.with_suffix(".part")
    for attempt in range(1, attempts + 1):
        try:
            await edge_tts.Communicate(text, voice, rate=rate).save(str(tmp))
            if tmp.stat().st_size >= MIN_BYTES:
                tmp.replace(out)
                return
            raise RuntimeError("empty audio")
        except Exception as exc:  # NoAudioReceived, network errors
            tmp.unlink(missing_ok=True)
            if attempt == attempts:
                raise RuntimeError(f"{out.name}: no audio after {attempts} tries ({exc})") from exc
            wait = 3 * attempt
            print(f"    {out.name}: no audio, retrying in {wait} s")
            await asyncio.sleep(wait)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="*", help="case ids to generate")
    parser.add_argument("--rate", default="+5%", help="speaking rate; paramedics talk fast")
    parser.add_argument("--overwrite", action="store_true", help="replace existing clips, including recordings")
    args = parser.parse_args()

    try:
        import edge_tts  # type: ignore
    except ImportError:
        sys.exit("edge-tts is not installed. Run: pip install edge-tts")

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if args.only:
        cases = [c for c in cases if c["id"] in set(args.only)]
    CLIPS.mkdir(parents=True, exist_ok=True)

    made = skipped = 0
    for i, case in enumerate(cases):
        recorded = [CLIPS / f"{case['id']}{ext}" for ext in RECORDED_EXTS if (CLIPS / f"{case['id']}{ext}").exists()]
        out = CLIPS / f"{case['id']}.mp3"
        have_good_mp3 = out.exists() and out.stat().st_size >= MIN_BYTES
        if (recorded or have_good_mp3) and not args.overwrite:
            skipped += 1
            continue
        voice = VOICES[i % len(VOICES)]
        await synthesize(edge_tts, case["transcript"], voice, args.rate, out)
        made += 1
        print(f"  {out.name}  ({voice})")
        await asyncio.sleep(1)  # be gentle with the free service
    print(f"Generated {made} clips, kept {skipped} existing, in {CLIPS}")


if __name__ == "__main__":
    asyncio.run(main())
