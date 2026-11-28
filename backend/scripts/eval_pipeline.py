"""Evaluate the handover pipeline against test-audio/cases.json, within free-tier limits.

Modes
  text   transcripts from cases.json -> extraction -> NEWS2/ESI   (1 Groq LLM call per case)
  audio  clips in test-audio/clips/<id>.<ext> -> speech-to-text -> extraction -> NEWS2/ESI
         add --noise snr5 (or snr10 / snr0) to use test-audio/noisy/<level>/<id>.wav

Free-tier protection (all on by default)
  * --set smoke runs 12 cases that cover all 3 languages, ESI 1-4, every AVPU level and an
    omission case. --set all runs all 33.
  * Paces itself at 50% of Groq's per-minute limits (--rate-fraction), read from Groq's own headers.
  * Stops before your daily Groq quota drops below 50% (--daily-reserve), so the demo keeps its share.
  * Never calls Gemini (your backup quota stays for the demo) unless you pass --use-gemini.
  * Speech-to-text results are cached per clip, so reruns don't spend Whisper calls again.
  * Waits out a rate limit and retries; --resume reruns only missing or failed cases.

Examples (from backend/, venv active, real Groq key in backend/.env)
  python scripts/eval_pipeline.py --mode text --resume
  python scripts/eval_pipeline.py --mode audio --resume
  python scripts/eval_pipeline.py --mode audio --noise snr5 --resume
"""

import argparse
import asyncio
import csv
import hashlib
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
TEST_AUDIO = REPO_ROOT / "test-audio"
ASR_CACHE = TEST_AUDIO / ".asr_cache.json"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

VITAL_FIELDS = ("sbp", "dbp", "hr", "rr", "spo2", "temp_c", "glucose_mgdl", "gcs")
AUDIO_EXTS = (".m4a", ".wav", ".mp3", ".mp4", ".webm", ".ogg")
CONTENT_TYPES = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".mp4": "audio/mp4",
                 ".webm": "audio/webm", ".ogg": "audio/ogg"}

# 12 cases: Tamil x5, Hindi x3, English x3, omission x1; ESI 1-4; AVPU A, P, V, U; IV / trauma / stroke
SMOKE_SET = ["TA-01", "TA-02", "TA-05", "TA-06", "TA-10", "HI-02", "HI-03", "HI-10",
             "EN-05", "EN-06", "EN-07", "OM-01"]

GROQ_ASR_RPM = 20          # free-tier speech-to-text requests per minute
DEFAULT_LLM_TPM = 8000     # free-tier tokens per minute for openai/gpt-oss-20b (read from headers when known)
DEFAULT_TOKENS_PER_CALL = 2200
RATE_LIMIT_MARKERS = ("429", "rate limit", "quota", "503", "overloaded")
TRANSIENT_MARKERS = ("timeout", "connecterror", "readerror", "remoteprotocolerror")
# Bump when extraction or scoring changes, so --resume re-tests cases measured with older code
EVAL_VERSION = "2026-11-28d"


class BudgetExhausted(RuntimeError):
    pass


def is_rate_limited(message: str) -> bool:
    low = message.lower()
    return any(m in low for m in RATE_LIMIT_MARKERS)


def is_transient(message: str) -> bool:
    low = message.lower()
    return any(m in low for m in TRANSIENT_MARKERS)


def retry_after_seconds(message: str, attempt: int) -> float:
    m = re.search(r"try again in ((?:[\d.]+(?:ms|h|m|s))+)", message)
    if m:
        from app.usage import parse_duration
        return min(90.0, (parse_duration(m.group(1)) or 0) + 2)
    return 20.0 * attempt


def script_of(text: str) -> str:
    """Which writing system a transcript came back in: answers 'Tamil script or English letters?'."""
    tamil = len(re.findall(r"[஀-௿]", text))
    deva = len(re.findall(r"[ऀ-ॿ]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    total = tamil + deva + latin or 1
    parts = [name for name, n in (("tamil", tamil), ("devanagari", deva), ("latin", latin)) if n / total > 0.15]
    return "+".join(parts) or "none"


def actual_value(atmist, f):
    if f in ("age", "sex", "eta_min", "time_of_onset_min"):
        return getattr(atmist, f)
    return getattr(atmist.vitals, f)


def find_clip(case_id: str, noise: str | None) -> Path | None:
    folder = TEST_AUDIO / "noisy" / noise if noise else TEST_AUDIO / "clips"
    # Noisy copies: the small phone-like .ogg wins over older large .wav files
    exts = (".ogg", ".mp3", ".m4a", ".wav", ".mp4", ".webm") if noise else AUDIO_EXTS
    for ext in exts:  # clean clips: your own recordings (.m4a) win over generated .mp3
        p = folder / f"{case_id}{ext}"
        if p.exists() and p.stat().st_size > 2000:
            return p
    return None


class Budget:
    """Paces calls to a fraction of the per-minute limits and protects the daily quota."""

    def __init__(self, rate_fraction: float, daily_reserve: float, max_llm_calls: int, max_tokens: int = 60000):
        self.rate_fraction = rate_fraction
        self.daily_reserve = daily_reserve
        self.max_llm_calls = max_llm_calls
        self.max_tokens = max_tokens
        self.last_start = 0.0

    def _llm(self):
        from app.usage import USAGE
        return USAGE.get("groq_llm")

    def _asr(self):
        from app.usage import USAGE
        return USAGE.get("groq_asr")

    def gap_seconds(self, uses_asr: bool) -> float:
        llm = self._llm()
        tpm = (llm.limit_tokens_minute if llm and llm.limit_tokens_minute else DEFAULT_LLM_TPM)
        per_call = (llm.tokens / max(1, llm.calls - llm.rate_limited)) if llm and llm.tokens else DEFAULT_TOKENS_PER_CALL
        gap = 60.0 * per_call / (tpm * self.rate_fraction)
        if uses_asr:
            gap = max(gap, 60.0 / (GROQ_ASR_RPM * self.rate_fraction))
        return gap

    async def before_case(self, uses_asr: bool) -> None:
        self.check_daily()
        llm = self._llm()
        # Per-minute tokens nearly gone: wait for the window to reset
        if llm and llm.remaining_tokens_minute is not None and llm.remaining_tokens_minute < 2 * DEFAULT_TOKENS_PER_CALL:
            wait = (llm.reset_tokens_sec or 30) + 1
            print(f"       per-minute tokens low ({llm.remaining_tokens_minute} left), waiting {wait:.0f} s")
            await asyncio.sleep(wait)
        wait = self.gap_seconds(uses_asr) - (time.monotonic() - self.last_start)
        if self.last_start and wait > 0:
            await asyncio.sleep(wait)
        self.last_start = time.monotonic()

    def check_daily(self) -> None:
        llm, asr = self._llm(), self._asr()
        if llm and llm.calls >= self.max_llm_calls:
            raise BudgetExhausted(f"reached --max-llm-calls ({self.max_llm_calls}) for this run")
        if llm and llm.tokens >= self.max_tokens:
            raise BudgetExhausted(f"reached --max-tokens ({self.max_tokens}) for this run")
        for name, u in (("extraction", llm), ("speech-to-text", asr)):
            if u and u.limit_requests_day and u.remaining_requests_day is not None:
                if u.remaining_requests_day < self.daily_reserve * u.limit_requests_day:
                    raise BudgetExhausted(
                        f"Groq {name} daily requests down to {u.remaining_requests_day}/{u.limit_requests_day}: "
                        f"stopping to keep {int(self.daily_reserve * 100)}% for the demo")


def load_asr_cache() -> dict:
    try:
        return json.loads(ASR_CACHE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def clip_key(clip: Path, model: str) -> str:
    digest = hashlib.sha1(clip.read_bytes()).hexdigest()[:16]
    return f"{clip.relative_to(TEST_AUDIO)}|{digest}|{model}"


async def run_case(item: dict, mode: str, noise: str | None, cache: dict) -> dict:
    from app.asr import transcribe_audio
    from app.config import get_settings
    from app.extract import extract_atmist
    from app.scoring.esi import compute_esi
    from app.scoring.news2 import compute_news2

    row: dict = {"id": item["id"], "lang": item["lang"], "version": EVAL_VERSION}
    transcript = item["transcript"]
    asr_ms = 0
    if mode == "audio":
        clip = find_clip(item["id"], noise)
        if clip is None:
            row["error"] = "no clip"
            return row
        key = clip_key(clip, get_settings().groq_asr_model)
        if key in cache:
            transcript, row["asr_provider"] = cache[key]["transcript"], cache[key]["provider"] + " (cached)"
            asr_ms = cache[key]["ms"]
        else:
            t0 = time.perf_counter()
            asr = await transcribe_audio(clip.read_bytes(), filename=clip.name,
                                         content_type=CONTENT_TYPES.get(clip.suffix.lower(), "audio/wav"))
            asr_ms = int((time.perf_counter() - t0) * 1000)
            transcript, row["asr_provider"] = asr.transcript, asr.provider
            if asr.provider == "groq-whisper":
                cache[key] = {"transcript": transcript, "provider": asr.provider, "ms": asr_ms}
                ASR_CACHE.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
        row["script"] = script_of(transcript)

    t1 = time.perf_counter()
    outcome = await extract_atmist(transcript)
    extract_ms = int((time.perf_counter() - t1) * 1000)
    news2 = compute_news2(outcome.atmist.vitals)
    esi = compute_esi(outcome.atmist, news2)

    exp = item["expected"]
    checked = [f for f in exp if f != "esi"]
    correct = [f for f in checked if actual_value(outcome.atmist, f) == exp[f]]
    wrong = {f: actual_value(outcome.atmist, f) for f in checked if f not in correct}
    hallucinated = {f: getattr(outcome.atmist.vitals, f) for f in VITAL_FIELDS
                    if f not in exp and getattr(outcome.atmist.vitals, f) is not None}

    row.update({
        "llm_provider": outcome.provider,
        "asr_ms": asr_ms,
        "extract_ms": extract_ms,
        "total_ms": asr_ms + extract_ms,
        "fields_checked": len(checked),
        "fields_correct": len(correct),
        "wrong": json.dumps(wrong, ensure_ascii=False) if wrong else "",
        "hallucinated": json.dumps(hallucinated) if hallucinated else "",
        "flags": len(outcome.flags),
        "news2": news2.total_score,
        "pred_esi": esi.level,
        "exp_esi": exp.get("esi", ""),
        "esi_match": (esi.level == exp["esi"]) if "esi" in exp else "",
        "complaint": outcome.atmist.mechanism_or_complaint or "",
        "treatments": "; ".join(outcome.atmist.treatments),
        "transcript": transcript,
    })
    return row


def summarise(rows: list[dict], label: str, case_set: str) -> dict:
    ok = [r for r in rows if not r.get("error")]
    checked = sum(r["fields_checked"] for r in ok)
    correct = sum(r["fields_correct"] for r in ok)
    esi_rows = [r for r in ok if r["esi_match"] != ""]
    # Latency only from fresh speech-to-text calls (cached transcripts would look too fast)
    lat = sorted(r["total_ms"] for r in ok if "cached" not in str(r.get("asr_provider", "")))
    by_lang = {}
    for lang in sorted({r["lang"] for r in ok}):
        lr = [r for r in ok if r["lang"] == lang]
        c, k = sum(r["fields_correct"] for r in lr), sum(r["fields_checked"] for r in lr)
        by_lang[lang] = round(100 * c / k, 1) if k else None
    scripts: dict[str, int] = {}
    for r in ok:
        if r.get("script"):
            scripts[r["script"]] = scripts.get(r["script"], 0) + 1
    return {
        "label": label,
        "case_set": case_set,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cases": len(rows),
        "errors": len(rows) - len(ok),
        "field_accuracy_pct": round(100 * correct / checked, 1) if checked else None,
        "field_accuracy_by_lang_pct": by_lang,
        "esi_match": f"{sum(1 for r in esi_rows if r['esi_match'])}/{len(esi_rows)}",
        "cases_with_hallucinated_vitals": sum(1 for r in ok if r["hallucinated"]),
        "median_ms": int(statistics.median(lat)) if lat else None,
        "p90_ms": lat[min(len(lat) - 1, int(0.9 * len(lat)))] if lat else None,
        "transcript_scripts": scripts,
        "providers": sorted({f"{r.get('asr_provider') or 'text'} | {r['llm_provider']}" for r in ok}),
    }


def load_previous(out_csv: Path) -> dict[str, dict]:
    kept: dict[str, dict] = {}
    if not out_csv.exists():
        return kept
    with out_csv.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("error") or r.get("version") != EVAL_VERSION:
                continue
            for k in ("asr_ms", "extract_ms", "total_ms", "fields_checked", "fields_correct", "flags", "news2", "pred_esi"):
                if r.get(k) not in (None, ""):
                    r[k] = int(r[k])
            r["esi_match"] = {"True": True, "False": False}.get(r.get("esi_match", ""), "")
            kept[r["id"]] = r
    return kept


def print_usage() -> None:
    from app.usage import USAGE
    for name, u in USAGE.items():
        day = (f", daily requests left {u.remaining_requests_day}/{u.limit_requests_day}"
               if u.limit_requests_day else "")
        print(f"  {name:10} calls {u.calls:3}  tokens {u.tokens:6}  rate-limited {u.rate_limited}{day}")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=("text", "audio"), default="text")
    parser.add_argument("--noise", help="noise level folder under test-audio/noisy, e.g. snr5")
    parser.add_argument("--set", dest="case_set", choices=("smoke", "all"), default="smoke")
    parser.add_argument("--only", nargs="*", help="case ids to run (overrides --set)")
    parser.add_argument("--resume", action="store_true", help="keep finished cases from the last results")
    parser.add_argument("--rate-fraction", type=float, default=0.5, help="share of per-minute limits to use")
    parser.add_argument("--daily-reserve", type=float, default=0.5, help="share of daily quota to leave untouched")
    parser.add_argument("--max-llm-calls", type=int, default=40, help="hard cap on extraction calls per run")
    parser.add_argument("--max-tokens", type=int, default=60000, help="hard cap on extraction tokens per run")
    parser.add_argument("--use-gemini", action="store_true", help="allow Gemini fallback (spends backup quota)")
    parser.add_argument("--allow-mock", action="store_true", help="allow the regex mock fallback")
    args = parser.parse_args()

    os.environ["MOCK_AI_FALLBACK"] = "true" if args.allow_mock else "false"
    os.environ["ENABLE_LOCAL_ASR_FALLBACK"] = "false"
    if not args.use_gemini:
        os.environ["GEMINI_API_KEY"] = ""  # keep the backup quota for the live demo
    from app.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    if not args.allow_mock and (not settings.groq_api_key or settings.groq_api_key.startswith("gsk_your_")):
        sys.exit("No GROQ_API_KEY in backend/.env. Add it, or pass --allow-mock.")

    cases = json.loads((TEST_AUDIO / "cases.json").read_text(encoding="utf-8"))
    wanted = args.only or (SMOKE_SET if args.case_set == "smoke" else [c["id"] for c in cases])
    cases = [c for c in cases if c["id"] in set(wanted)]
    set_name = "custom" if args.only else args.case_set

    label = args.mode + (f"_{args.noise}" if args.noise else "")
    out_csv = TEST_AUDIO / f"results_{label}.csv"
    kept = load_previous(out_csv) if args.resume else {}
    todo = [c for c in cases if c["id"] not in kept]
    est_min = len(todo) * Budget(args.rate_fraction, 0, 0).gap_seconds(args.mode == "audio") / 60
    print(f"{label}: {len(cases)} cases ({set_name}), {len(cases) - len(todo)} already done, "
          f"{len(todo)} to run, about {est_min:.0f} min at {int(args.rate_fraction * 100)}% of the per-minute limit")

    budget = Budget(args.rate_fraction, args.daily_reserve, args.max_llm_calls, args.max_tokens)
    cache = load_asr_cache()
    rows: list[dict] = []
    stopped = None
    for item in cases:
        if item["id"] in kept:
            rows.append(kept[item["id"]])
            continue
        if stopped:
            rows.append({"id": item["id"], "lang": item["lang"], "error": f"not run: {stopped}"})
            continue
        row = {"id": item["id"], "lang": item["lang"], "error": "not run"}
        for attempt in range(1, 4):
            try:
                await budget.before_case(uses_asr=args.mode == "audio")
                row = await run_case(item, args.mode, args.noise, cache)
                break
            except BudgetExhausted as exc:
                stopped = str(exc)
                row = {"id": item["id"], "lang": item["lang"], "error": f"not run: {stopped}"}
                print(f"STOP   {stopped}")
                break
            except Exception as exc:  # keep going; one failure should not hide the rest
                msg = str(exc)
                row = {"id": item["id"], "lang": item["lang"], "error": msg[:300]}
                if attempt < 3 and is_rate_limited(msg):
                    wait = retry_after_seconds(msg, attempt)
                    print(f"{item['id']:6} rate limited, waiting {wait:.0f} s, then retrying")
                    await asyncio.sleep(wait)
                    continue
                if attempt < 3 and is_transient(msg):
                    print(f"{item['id']:6} timed out ({msg[:60]}), retrying in 10 s")
                    await asyncio.sleep(10)
                    continue
                break
        rows.append(row)
        if not row.get("error"):
            note = f" (expected {row['exp_esi']})" if row["esi_match"] is False else ""
            hall = f", INVENTED {row['hallucinated']}" if row["hallucinated"] else ""
            print(f"{row['id']:6} {row['fields_correct']}/{row['fields_checked']} fields, ESI {row['pred_esi']}{note}, "
                  f"{row['total_ms']} ms{hall}")
        elif not stopped:
            print(f"{row['id']:6} ERROR {row['error'][:150]}")

    fields = ["id", "lang", "script", "asr_provider", "llm_provider", "asr_ms", "extract_ms", "total_ms",
              "fields_checked", "fields_correct", "wrong", "hallucinated", "flags", "news2", "pred_esi",
              "exp_esi", "esi_match", "complaint", "treatments", "error", "version", "transcript"]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    summary = summarise(rows, label, set_name)
    if any("mock" in p for p in summary["providers"]):
        summary["warning"] = "Ran on the regex mock fallback: not a measurement of the real system"
    summary_path = TEST_AUDIO / "summary.json"
    all_summaries = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    all_summaries[label] = summary
    summary_path.write_text(json.dumps(all_summaries, indent=2, ensure_ascii=False) + "\n")

    print("\n" + json.dumps(summary, indent=2, ensure_ascii=False))
    print("\nQuota used by this run:")
    print_usage()
    print(f"\nRows -> {out_csv}\nSummary -> {summary_path}")
    if stopped:
        print(f"\nStopped early: {stopped}. Run again tomorrow with --resume to finish.")


if __name__ == "__main__":
    asyncio.run(main())
