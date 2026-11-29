# GoldenHour Voice — Working Prototype

Voice-first, code-switched (Tamil / Hindi / English) ambulance-to-ER handover system.  
**Core safety principle:** *The LLM extracts the handover; deterministic Python rules alone set acuity.*

---

## Quick start (one command, no keys needed)

```bash
git clone https://github.com/Gurucharan092/Voice-AI.git
cd Voice-AI
docker compose up --build
```

Open **http://localhost:3000** in **Chrome or Edge** (needed for browser speech recognition and the microphone).

1. Click **Open ER** to see the live incoming board.
2. In a second tab, open http://localhost:3000, click **Open EMT**, hold the button and speak a handover, e.g.
   *"58 year old male, chest pain since 30 minutes, BP 90 by 60, pulse 120, SpO2 91, ETA 10 minutes."*
3. The structured, triaged case appears on the ER board in real time.

**Without any `.env` or API keys** the app runs in *demo mode*: both portals open without an account,
speech is recognised by the browser, and the built-in rule-based extractor fills the handover. The EMT
screen shows a "Browser Speech Mode" notice saying which key enables cloud AI.

**Optional keys:** copy `.env.example` to `.env` and set `GROQ_API_KEY` / `GEMINI_API_KEY` (Whisper +
LLM extraction with automatic Tamil / Hindi / English code-switching) and `SUPABASE_*` / `VITE_SUPABASE_*`
(real EMT / ER accounts). Then run `docker compose up --build` again.

### Local AI mode (no keys, runs fully on your laptop)

```bash
docker compose -f docker-compose.yml -f docker-compose.local-ai.yml up --build
```

Adds **faster-whisper** speech-to-text (`large-v3-turbo`, built into the image), **Ollama + qwen2.5:3b** for
handover extraction, and **PostgreSQL** instead of SQLite. No API keys, and speech is transcribed on the
machine. The first run downloads about 4 GB and takes a few minutes; later runs start in seconds. Needs
about 6 GB of Docker memory (the Docker Desktop default on a 16 GB laptop is 8 GB). Everything runs on the
CPU, so expect roughly 15–40 s per handover on a laptop (qwen2.5:3b extraction ~13 s on an M2). For faster
but less accurate Tamil/Hindi speech recognition, prefix the command with `LOCAL_WHISPER_MODEL=small`.
Stop with `Ctrl+C`, then `docker compose -f docker-compose.yml -f docker-compose.local-ai.yml down`.

| Mode | Command | Speech-to-text | Extraction | Database |
|---|---|---|---|---|
| Default (no keys) | `docker compose up --build` | Browser (Chrome) | Rule-based parser | SQLite |
| Local AI | `... -f docker-compose.local-ai.yml up --build` | faster-whisper (local) | qwen2.5:3b via Ollama (local) | PostgreSQL |
| Cloud (keys in `.env`) | `docker compose up --build` | Groq Whisper → Gemini | Groq → Gemini | SQLite / Supabase |

Providers are tried in order Groq → Gemini → local → rule-based, so each mode falls back to the next.

---

## 1. Architecture Flow

```text
+--------------------------+        audio (webm/mp4)        +-----------------------------------+
|  EMT Phone (/emt)        | -----------------------------> |  FastAPI Backend (backend/)       |
|  - Full-screen PTT       |                                |  1. ASR (Groq Whisper -> local    |
|  - Live level meter      |   1 spoken follow-up (ta/hi/en)|     faster-whisper fallback)      |
|  - 1-tap vitals chips    | <----------------------------- |  2. Extract (Groq Llama-3.1-8b -> |
|  - En-route Update btn   |                                |     Gemini Flash JSON failover)   |
|  - Bay Ready full-screen | <==== WS /ws/emt/{id} ======== |  3. Validate (Pydantic + sanity   |
+--------------------------+        bay.ready               |     ranges + digit verification)  |
             |                                              |  4. Score (Pure Python NEWS2 +    |
             | Backend unreachable (<160-char SMS)          |     ESI rules + bay-prep list)    |
             +---------> sms:?body=GH1|...                  |  5. Follow-up (max 1 missing key) |
                                   |                        |  6. Store (SQLite/Postgres) &     |
                                   v                        |     Broadcast (WS /ws/er)         |
                          POST /api/sms/ingest              +-----------------------------------+
                                   |                                         |
                                   +-----------------------------------------+
                                                                             | WS /ws/er
                                                                             v
                                                            +-----------------------------------+
                                                            |  ER Command Board (/er)           |
                                                            |  - English ATMIST card + audit    |
                                                            |  - Color ESI badge + NEWS2 trace  |
                                                            |  - Vitals timeline & ETA timer    |
                                                            |  - Tickable bay-prep checklist    |
                                                            |  - "Bay Ready" + "Paste SMS" box  |
                                                            +-----------------------------------+
```

### API & WebSocket Contract

| Endpoint / Event | Direction | Purpose |
|---|---|---|
| `GET /health` | Healthcheck | Verify backend readiness & active providers |
| `POST /api/handover` | EMT -> Backend | New case from audio; returns ATMIST, NEWS2/ESI scores, trace, follow-up `question_id` |
| `POST /api/handover/{id}/answer` | EMT -> Backend | Spoken answer to single follow-up question, merged into existing case |
| `POST /api/handover/{id}/confirm` | EMT -> Backend | Spoken reply to the vitals read-back: "correct" (no AI call) or a correction, which is re-scored |
| `POST /api/cases/{id}/confirm-vitals` | EMT -> Backend | One-tap "vitals correct" |
| `POST /api/handover/{id}/update` | EMT -> Backend | En-route voice update appended to vitals timeline & re-scored |
| `PATCH /api/cases/{id}/vitals` | EMT -> Backend | 1-tap chip correction from EMT screen |
| `POST /api/cases/{id}/bay-ready` | ER -> Backend | Confirms bay number and pushes `bay.ready` to EMT |
| `POST /api/sms/ingest` | SMS / ER -> Backend | Decodes the `<160`-char `GH1|...` packet; updates the existing case when the packet ends in its `#ID`, otherwise creates a `"via SMS"` case |
| `POST /api/sms/webhook?token=…` | SMS gateway -> Backend | Android forwarder app posts incoming SMS; `GH1` packets become or update cases, other SMS are ignored (docs/SMS_GATEWAY.md) |
| `GET /api/cases` | ER -> Backend | Loads active cases on initial load / refresh |
| `GET /api/cases/{id}` | EMT -> Backend | Re-checks one case after reconnect or returning to the tab |
| `WS /ws/er` | Backend -> ER | Pushes `case.created`, `case.updated`, `vitals.appended` |
| `WS /ws/emt/{id}` | Backend -> EMT | Pushes `bay.ready` confirmation with bay number |

---

## 2. Repository Layout

```text
voiceai/
├── README.md
├── .env.example                 # Template for backend + frontend settings
├── render.yaml                  # Optional Render blueprint for the backend
├── shared/sms_vectors.json      # SMS packets both encoders must produce (Python + TypeScript tests)
├── backend/
│   ├── requirements.txt         # App dependencies (incl. Postgres driver)
│   ├── requirements-dev.txt     # Test tools: edge-tts (clips, prompts), numpy (noise mixing)
│   ├── app/
│   │   ├── main.py              # FastAPI app, REST endpoints, WebSocket hub
│   │   ├── config.py            # Settings: keys, models, per-provider timeouts
│   │   ├── db.py                # SQLModel engine (SQLite locally, Postgres when deployed)
│   │   ├── schema.py            # ATMIST, Vitals, Case, Timeline, WebSocket models
│   │   ├── pipeline.py          # 6-step handover, answer, update and SMS pipeline
│   │   ├── asr.py               # Groq Whisper -> Gemini audio -> local faster-whisper
│   │   ├── extract.py           # Normalisation + Groq JSON -> Gemini failover + validation
│   │   ├── followup.py          # One missing-field question per turn (Tamil / Hindi / English)
│   │   ├── readback.py          # Vitals read-back text + yes / correction classifier
│   │   ├── usage.py             # Free-tier usage read from Groq's rate-limit headers
│   │   ├── sms.py               # <160-char GH1|... encoder/decoder with case reference
│   │   └── scoring/
│   │       ├── news2.py         # Deterministic NEWS2
│   │       └── esi.py           # Deterministic ESI + bay-prep + rule trace
│   ├── scripts/
│   │   ├── run_phase9.sh        # One command: tests + real-model eval + noise + failover
│   │   ├── eval_pipeline.py     # Field accuracy, ESI, hallucinations, latency, transcript script
│   │   ├── generate_test_audio.py   # Synthetic spoken clips for every case (edge-tts)
│   │   ├── make_noisy_clips.py  # Siren + road noise at SNR 10 / 5 / 0 dB
│   │   ├── latency_probe.py     # End-to-end upload latency against a running backend
│   │   ├── failover_check.py    # Proves Gemini takes over when Groq is missing
│   │   └── generate_prompt_audio.py # Follow-up question mp3s in ta / hi / en
│   └── tests/                   # pytest: NEWS2/ESI edges, normalisation, SMS, providers, API/WS
├── frontend/
│   ├── vercel.json              # SPA rewrite for Vercel (deployment)
│   ├── scripts/check-sms-vectors.mjs  # npm run test:sms
│   ├── public/prompts/          # Generated follow-up audio: <lang>/<question_id>.mp3
│   └── src/
│       ├── types/handover.ts    # TypeScript mirror of schema.py
│       ├── lib/                 # API client (30 s pipeline limit, health check), audio, SMS
│       ├── hooks/               # Auto-reconnecting WebSocket hook
│       └── pages/               # Emt.tsx (/emt) and Er.tsx (/er)
├── admin-web/                   # Standalone administrator sign-in and ER approval app
│   ├── vercel.json              # SPA rewrite for separate Vercel deployment
│   └── src/
├── docs/DEMO.md                 # Demo script, paramedic script, stage checklist
└── test-audio/
    ├── cases.json               # 33 scripted handovers + full answer sheets (incl. 3 omission cases)
    ├── clips/                   # Your recordings (<id>.m4a) or generated clips (<id>.mp3)
    ├── noisy/snr10|snr5|snr0/   # Siren-mixed copies
    └── results_*.csv, summary.json  # Eval output
```

---

## 3. Configuration

### Backend (`backend/.env`)

Copy the template and fill in the keys (never commit `.env`):

```bash
cp .env.example backend/.env
```

| Setting | What it does |
|---|---|
| `GROQ_API_KEY` | Speech-to-text (`whisper-large-v3-turbo`) and extraction. https://console.groq.com/keys |
| `GEMINI_API_KEY` | Failover for both steps. https://aistudio.google.com/apikey |
| `GROQ_LLM_MODEL` | `openai/gpt-oss-20b` (default, sent with low reasoning effort) or `llama-3.1-8b-instant`; compare with the eval |
| `ASR_TIMEOUT_SEC` / `LLM_TIMEOUT_SEC` | Per-provider limits, 8 s / 6 s. Worst case with every fallback stays under the phone's 30 s limit |
| `DATABASE_URL` | `sqlite:///./goldenhour.db` locally. SQLite files do not survive restarts on Render's free tier, so use a Supabase Postgres URI when deployed (`postgres://` is accepted) |
| `CORS_ORIGINS` | Allowed frontend origins, comma-separated |
| `ENABLE_LOCAL_ASR_FALLBACK` | `true` to use faster-whisper on the laptop if both clouds fail (`pip install faster-whisper`) |
| `SMS_WEBHOOK_TOKEN` | Secret for the SMS gateway URL. Empty turns the webhook off. Setup: `docs/SMS_GATEWAY.md` |
| `MOCK_AI_FALLBACK` | `false` for real runs. `true` only for UI rehearsal without keys: the regex parser is not the product |

### Frontend (`frontend/.env.local`, optional)

| Setting | What it does |
|---|---|
| `VITE_ER_SMS_NUMBER` | Number of the ER's Android gateway phone for the 2G fallback, e.g. `+919800000000`. Without it the paramedic picks the recipient |
| `VITE_API_URL` / `VITE_WS_URL` | Only for a deployed build; the dev server proxies `/api` and `/ws` to `localhost:8000` |

---

## 4. Run it on a Mac

```bash
# Backend
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev -- --host
```

- ER board: http://localhost:5173/er
- EMT view on the laptop: http://localhost:5173/emt

### On the phone (needs HTTPS for the microphone)

```bash
brew install cloudflared
cloudflared tunnel --url http://localhost:5173
```

Open the printed `https://<random>.trycloudflare.com/emt` on the phone. The Vite dev server already
allows `*.trycloudflare.com` and `*.ngrok-free.app`, and proxies `/api` and `/ws` to the backend, so
one tunnel is enough.

### Follow-up question audio (once)

```bash
cd backend && pip install -r requirements-dev.txt
python scripts/generate_prompt_audio.py      # writes frontend/public/prompts/{ta,hi,en}/*.mp3
```

Without these files the phone uses its own Tamil / Hindi voice, and falls back to English if it has none.

---

## 5. Tests

```bash
cd backend && python -m pytest -q          # 128 tests, no network needed
cd frontend && npm run test:sms            # TypeScript SMS encoder matches the Python one
```

### Phase 9: measure the real system

```bash
brew install ffmpeg
cd backend && source .venv/bin/activate
pip install -r requirements-dev.txt
bash scripts/run_phase9.sh
```

This runs the unit tests, makes spoken clips for all 33 cases (your own recordings in
`test-audio/clips/<id>.m4a` are kept and used instead), mixes siren noise at three levels, evaluates the
real Groq / Gemini pipeline on text, clean audio and each noise level, and checks failover. Each run
writes `test-audio/results_<run>.csv`; `test-audio/summary.json` collects the headline numbers for the
slides: field accuracy (overall and per language), ESI match, cases with hallucinated vitals, median and
p90 latency, and which script the transcripts came back in (English letters, Tamil, Devanagari).

The eval refuses to run on the regex mock fallback unless you pass `--allow-mock`. The old
`test-audio/results.csv` came from the mock fallback and is superseded.

End-to-end latency as the phone sees it (backend running):

```bash
python scripts/latency_probe.py --clip ../test-audio/clips/TA-01.mp3 --runs 20 --label wifi
```

Run it again on your phone hotspot with `--label hotspot`.

---

## 6. Safety notes

- The LLM only extracts what was said. Every vital it returns must appear as digits in the normalised
  transcript, or it is dropped and flagged "please confirm".
- Normalisation joins split numbers ("pulse 1 18" -> 118) only right after a vital keyword and never
  before minutes, hours or litres, so "SpO2 90 5 minutes" stays SpO2 90.
- Every handover and en-route update is read back to the paramedic ("Heard: BP 90 over 60, pulse 118...
  correct?"). Speech-to-text can mishear a number over a siren in a way no automatic check can catch
  (122 heard as 120), so the paramedic confirms or corrects it by voice or tap, and the ER board shows
  whether the vitals are confirmed. A plain "correct" / "sari" / "haan" uses a fixed word list, not the AI.
- NEWS2 and ESI are plain Python rules with a trace on every card. The ESI 1 shock rule
  (SBP <= 90 with chest pain, trauma or HR >= 110) is a prototype rule, not a validated protocol.
- This is a hackathon prototype for decision support, not a medical device.

---

## 7. Steps of Development (48-Hour Blueprint)

| Phase | Hours | Owner | Deliverable / Exit Criteria |
|---|---|---|---|
| **Phase 0: Setup & HTTPS** | 0–3 | Both | Repo scaffold, `.env` keys verified, `/health` & `/emt` + `/er` routes deployed over HTTPS for mic access |
| **Phase 1: Contract & Mock Loop** | 3–8 | Both | Freeze `schema.py` & `handover.ts`; **Checkpoint (Hr 8):** phone tap produces a card on `/er` |
| **Phase 2: Voice Capture & ASR** | 6–12 | M2 + M1 | Full-screen PTT + level meter + `asr.py` (Groq Whisper `auto` + clinical prompt + `faster-whisper` fallback) |
| **Phase 3: ATMIST Extraction** | 10–16 | M1 | `extract.py` with Llama JSON mode + Gemini failover + normalization + sanity ranges + digit verification |
| **Phase 4: NEWS2 / ESI Engine** | 12–18 | M1 | Pure-Python `news2.py` & `esi.py` + `pytest`; **Checkpoint (Hr 18):** real transcript -> rule-scored card |
| **Phase 5: Follow-up & TTS** | 18–24 | M1 + M2 | `followup.py` single critical question + auto-play prompt + auto-record answer + 1-tap vitals chips |
| **Phase 6: ER Command Board** | 8–26 | M2 | High-contrast `/er` board, ATMIST order, color ESI/NEWS2 + rule trace, timeline, tickable checklist, chime |
| **Phase 7: En-Route Updates & Bay Ready** | 24–30 | Both | `/update` timeline diffs + `bay-ready` push; **Checkpoint (Hr 30):** full two-way loop live |
| **Phase 8: 2G SMS Fallback** | 30–34 | M1 + M2 | `sms.py` `<160`-char packet, backend-unreachable `sms:` launcher, `/api/sms/ingest` + `/er` Paste SMS box |
| **Phase 9: Noise Hardening & Freeze** | 34–42 | Both | Test 30 scripted clips + siren noise (`eval_pipeline.py` -> `results.csv`), **Feature Freeze (Hr 42)** |
| **Phase 10: Rehearsal & Pitch** | 42–48 | Both | 5x live hotspot rehearsals, 90s backup video, 7-slide deck with measured latency & accuracy |

---

---

## 8. Deployment status and next steps

### Completed

- EMT and ER are served by one frontend. The login page offers an EMT or ER choice and checks that
  the signed-in account has the matching assigned role.
- The administrator approval interface is a separate app in `admin-web/`. The backend authorizes
  approval requests using the server-side `ADMIN_USER_EMAILS` allowlist.
- Supabase Auth/profile integration, role checks, ER approval endpoints, and database row-level
  security are implemented. The SQL setup script is `backend/supabase-auth.sql`.
- Main frontend and admin app production builds passed, and the backend test suite passed
  (165 tests) before publishing.
- These changes were pushed to GitHub `main` in commit `afffa80`
  (`Add shared Supabase auth and separate admin app`).

### Not completed yet

- No production backend or frontend has been deployed. No production URLs have been issued.
- No AWS service has been created or configured. AWS was discussed as an option because the user
  prefers not to provide card details; account eligibility and signup requirements have not been
  confirmed.
- `render.yaml` is still present as an optional Render Blueprint, but Render has not been selected
  or deployed. If a hosting provider requires card details, stop rather than enter payment
  information; choose a provider/account plan that meets the user's no-card requirement.
- Production environment variables, CORS origins, and Supabase Auth redirect URLs must be filled
  in only after the backend and both frontend deployment URLs are known.

### Deployment architecture when a backend host is selected

Use one backend service and two frontend deployments, all connected to the same Supabase project:

1. **EMT + ER frontend:** deploy `frontend/` as one app. Its login page offers EMT and ER.
2. **Admin frontend:** deploy `admin-web/` as a separate sign-in and ER-approval app, with no public
   signup.
3. **Backend:** deploy the FastAPI service in `backend/` to a host that supports the app's REST
   endpoints and persistent WebSocket routes (`/ws/er` and `/ws/emt/{case_id}`). Keep Supabase
   PostgreSQL as the shared database and Supabase Auth as the shared identity provider.

Set the following environment values in the hosting provider's private environment settings;
never commit real values or put database credentials/service-role keys in either frontend:

- **Backend:** `DATABASE_URL` (Supabase PostgreSQL connection string), `SUPABASE_URL`,
  `SUPABASE_ANON_KEY`, `ADMIN_USER_EMAILS` (include the confirmed
  `gouthamrajendran06@gmail.com` administrator), `CORS_ORIGINS` (both deployed frontend origins,
  comma-separated without trailing slashes), and the configured AI provider keys.
- **EMT + ER frontend:** `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_URL`,
  `VITE_WS_URL`, and `VITE_ER_SMS_NUMBER` if SMS launch is used.
- **Admin frontend:** the same `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`, plus
  `VITE_API_URL` pointing to the same backend as the EMT/ER app.

Before accepting new sign-ups, apply `backend/supabase-auth.sql` in the intended Supabase project
and enable email/password sign-in. Confirm the administrator account exists and is email-verified.
Configure both deployed frontend origins in Supabase Auth's allowed redirect URLs. EMT sign-ups
receive an approved EMT profile after email verification; ER sign-ups receive a pending ER profile
and require administrator approval. Test the backend `/health`, EMT login, ER pending/approval
flow, and WebSocket updates after deployment.

For testing without a hosted backend, the backend can be run locally and exposed temporarily with a
tunnel, but the development machine and tunnel must remain online. That is not production hosting.
