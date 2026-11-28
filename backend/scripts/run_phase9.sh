#!/usr/bin/env bash
# Phase 9 on the FREE tier. Run from backend/ with the venv active and your Groq key in backend/.env:
#
#   bash scripts/run_phase9.sh            # 12-case smoke set: text, clean audio, siren at SNR 5 dB (~20 min)
#   ALL=1 bash scripts/run_phase9.sh      # all 33 cases (do this on a different day from the smoke run)
#
# What keeps it inside the free tier:
#   - paces itself at 50% of Groq's per-minute limits and stops if a daily quota drops below 50%
#   - never calls Gemini (your backup quota stays for the demo)
#   - caches speech-to-text per clip, and --resume skips cases already measured with the current code
# Budget for the default run: about 36 extraction calls (~80k tokens) and 24 speech-to-text calls.
# Do NOT run it on demo day.
set -euo pipefail
cd "$(dirname "$0")/.."

SET="smoke"
[[ "${ALL:-0}" == "1" ]] && SET="all"

echo "== 1/4 Unit tests (no API calls)"
python -m pytest -q

echo "== 2/4 Test clips (free Edge voices, no Groq quota; keeps your own recordings)"
python scripts/generate_test_audio.py

echo "== 3/4 Siren-mixed copies (local, no API calls)"
python scripts/make_noisy_clips.py --snr 5

echo "== 4/4 Real-model eval ($SET set)"
for r in "--mode text" "--mode audio" "--mode audio --noise snr5"; do
  echo "-- eval $r"
  # shellcheck disable=SC2086
  python scripts/eval_pipeline.py $r --set "$SET" --resume
  sleep 60  # let the per-minute window reset fully between runs
done

echo "== Summary"
python - <<'PY'
import json, pathlib
s = json.loads(pathlib.Path("../test-audio/summary.json").read_text())
print(f"{'run':14} {'set':6} {'done':>6} {'fields':>8} {'ESI':>7} {'invented':>9} {'median':>8}  transcript script")
for k in ("text", "audio", "audio_snr5", "audio_snr10", "audio_snr0"):
    v = s.get(k)
    if not v or v.get("case_set") not in ("smoke", "all"):
        continue  # skip results from older test runs
    done = f"{v['cases'] - v['errors']}/{v['cases']}"
    print(f"{k:14} {v.get('case_set', '?'):6} {done:>6} {str(v['field_accuracy_pct'])+'%':>8} {v['esi_match']:>7} "
          f"{v['cases_with_hallucinated_vitals']:>9} {str(v['median_ms'])+' ms':>8}  {v['transcript_scripts']}")
PY
echo "If 'done' is below the case count, run this script again later: it continues where it stopped."
