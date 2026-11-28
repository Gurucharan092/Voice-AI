"""Measure end-to-end latency the way the phone sees it: upload a clip to a running backend N times.

Start the backend first (uvicorn app.main:app --port 8000), then:
    python scripts/latency_probe.py --clip ../test-audio/clips/TA-01.mp3                 # 5 runs, 30 s apart
    python scripts/latency_probe.py --url https://your-tunnel.trycloudflare.com --clip ../test-audio/clips/TA-01.mp3

Each run costs 1 speech-to-text call and 1 extraction call (about 2,000 tokens), so the default is
5 runs spaced 30 s apart: well inside the free tier.

Each run creates a case on the ER board; run it before resetting the demo database.
Results are added to test-audio/summary.json under "latency_<label>".
"""

import argparse
import json
import statistics
import time
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
SUMMARY = REPO_ROOT / "test-audio" / "summary.json"
TYPES = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".webm": "audio/webm", ".ogg": "audio/ogg"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--clip", required=True, type=Path)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--pause", type=float, default=30.0, help="seconds between runs (free-tier limits)")
    parser.add_argument("--label", default="wifi", help="e.g. wifi or hotspot")
    args = parser.parse_args()

    audio = args.clip.read_bytes()
    ctype = TYPES.get(args.clip.suffix.lower(), "audio/wav")
    times, failures, providers = [], 0, set()
    with httpx.Client(timeout=35) as client:
        for i in range(args.runs):
            if i:
                time.sleep(args.pause)
            t0 = time.perf_counter()
            try:
                r = client.post(f"{args.url}/api/handover", files={"audio": (args.clip.name, audio, ctype)})
                r.raise_for_status()
                ms = int((time.perf_counter() - t0) * 1000)
                case = r.json()["case"]
                providers.add(f"{case.get('asr_provider')} | {case.get('llm_provider')}")
                times.append(ms)
                print(f"run {i + 1:2}: {ms} ms  ESI {case['scoring']['esi']['level']}")
            except Exception as exc:
                failures += 1
                print(f"run {i + 1:2}: FAILED {str(exc)[:120]}")

    if not times:
        raise SystemExit("All runs failed. Is the backend running and are the API keys set?")
    times.sort()
    result = {
        "url": args.url,
        "clip": args.clip.name,
        "runs": args.runs,
        "failures": failures,
        "median_ms": int(statistics.median(times)),
        "p90_ms": times[min(len(times) - 1, int(0.9 * len(times)))],
        "max_ms": times[-1],
        "providers": sorted(providers),
    }
    summaries = json.loads(SUMMARY.read_text()) if SUMMARY.exists() else {}
    summaries[f"latency_{args.label}"] = result
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(summaries, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
