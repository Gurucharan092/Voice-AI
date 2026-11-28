"""Mix ambulance noise into every clip: test-audio/clips/<id>.* -> test-audio/noisy/snr<N>/<id>.ogg

The noise is generated, not downloaded: a two-tone siren wail, road rumble (brown noise) and engine
hum. It is mixed at a fixed signal-to-noise ratio against each clip's own loudness:
  snr10  noisy cabin, windows closed
  snr5   siren on, close-talk mic
  snr0   siren as loud as the speaker (hard case)

Output is Opus in .ogg at 24 kbit/s, about the size a phone browser uploads (a .wav is 10x larger
and its slow upload caused speech-to-text timeouts in testing).

Needs numpy and ffmpeg (macOS: brew install ffmpeg).
    pip install numpy
    python scripts/make_noisy_clips.py
    python scripts/make_noisy_clips.py --snr 5
"""

import argparse
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIPS = REPO_ROOT / "test-audio" / "clips"
NOISY = REPO_ROOT / "test-audio" / "noisy"
RATE = 16000
AUDIO_EXTS = (".m4a", ".wav", ".mp3", ".webm", ".mp4", ".ogg")


def decode(path: Path) -> np.ndarray:
    """Any audio file -> 16 kHz mono float32 in [-1, 1] via ffmpeg."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"]
    try:
        raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    except FileNotFoundError:
        sys.exit("ffmpeg not found. macOS: brew install ffmpeg")
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def ambulance_noise(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(n) / RATE
    # Siren: frequency sweeps 650 -> 1450 Hz and back every 3.2 s, plus its 2nd harmonic
    sweep = 650 + 800 * (0.5 - 0.5 * np.cos(2 * np.pi * t / 3.2))
    phase = 2 * np.pi * np.cumsum(sweep) / RATE
    siren = np.sin(phase) + 0.3 * np.sin(2 * phase)
    # Road rumble: brown noise, high-passed lightly so it is not pure DC drift
    brown = np.cumsum(rng.standard_normal(n))
    brown -= np.convolve(brown, np.ones(400) / 400, mode="same")
    brown /= np.max(np.abs(brown)) + 1e-9
    hum = 0.5 * np.sin(2 * np.pi * 85 * t) + 0.25 * np.sin(2 * np.pi * 170 * t)
    noise = 0.55 * siren / np.max(np.abs(siren)) + 0.35 * brown + 0.10 * hum
    return noise.astype(np.float32)


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x)) + 1e-12))


def mix(speech: np.ndarray, snr_db: float, seed: int) -> np.ndarray:
    noise = ambulance_noise(len(speech), seed)
    voiced = speech[np.abs(speech) > 0.02]  # loudness of the speech itself, not the silences
    target = rms(voiced if len(voiced) else speech) / (10 ** (snr_db / 20))
    out = speech + noise * (target / rms(noise))
    peak = np.max(np.abs(out))
    return out / peak * 0.95 if peak > 0.95 else out


def write_wav(path: Path, x: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def write_ogg(path: Path, x: np.ndarray) -> None:
    """Opus at 24 kbit/s, like a phone's MediaRecorder upload; falls back to .wav without libopus."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes()
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-",
           "-c:a", "libopus", "-b:a", "24k", str(path)]
    done = subprocess.run(cmd, input=pcm, capture_output=True)
    if done.returncode != 0:
        write_wav(path.with_suffix(".wav"), x)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--snr", type=float, nargs="*", default=[10, 5, 0], help="SNR levels in dB")
    args = parser.parse_args()

    clips = {}
    for p in sorted(CLIPS.glob("*")):
        if p.suffix.lower() in AUDIO_EXTS:
            clips.setdefault(p.stem, p)  # one clip per case id; recordings (.m4a) sort first
    if not clips:
        sys.exit(f"No clips in {CLIPS}. Record them or run scripts/generate_test_audio.py first.")

    for snr in args.snr:
        folder = NOISY / f"snr{int(snr)}"
        for i, (case_id, path) in enumerate(clips.items()):
            write_ogg(folder / f"{case_id}.ogg", mix(decode(path), snr, seed=i))
        print(f"snr{int(snr)}: {len(clips)} clips -> {folder}")


if __name__ == "__main__":
    main()
