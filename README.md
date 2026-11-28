# GoldenHour Voice — Working Prototype

Voice-first, code-switched (Tamil / Hindi / English) ambulance-to-ER handover system.  
**Core safety principle:** *The LLM extracts the handover; deterministic Python rules alone set acuity.*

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
├── render.yaml                  # Render blueprint for the backend (deployment)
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

## 8. Deployment (later)

- Backend: Render blueprint in `render.yaml`. Set `GROQ_API_KEY`, `GEMINI_API_KEY`, `DATABASE_URL`
  (Supabase Postgres), `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `CORS_ORIGINS` in the dashboard.
  Hit `/health` a few minutes before presenting:
  free instances sleep and take up to a minute to wake.
- Frontend: Vercel, root `frontend/`, with `VITE_API_URL`, `VITE_WS_URL` and `VITE_ER_SMS_NUMBER` set.
  Also set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` to enable the sign-in page. The anon/publishable
  key is intended for browser use; never put the database password or Supabase service-role key in Vercel.
  `vercel.json` sends every route to the app except `/prompts/` and `/assets/`.
- Keep the cloudflared tunnel to the laptop ready as the stage backup.

Before accepting sign-ups, run `backend/supabase-auth.sql` in the Supabase SQL Editor. This creates
`public.user_profiles`, links each profile to `auth.users`, and installs a trigger that creates an
approved EMT profile or a pending ER profile from the selected sign-up role. Enable email/password
sign-in in Supabase Auth. EMT accounts can use the EMT portal after email verification. ER accounts
remain blocked until an administrator changes their `status` from `pending` to `approved` in the
Supabase Table Editor.
Accounts created directly from the Supabase dashboard without role metadata receive a pending ER
profile by default; the configured administrator email is authorized separately by the backend.

Set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` in Vercel (and locally in
`frontend/.env.local`) using the project URL and publishable/anon key from Supabase. Set
`SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `ADMIN_USER_EMAILS` in Render as well. `ADMIN_USER_EMAILS`
is a comma-separated allowlist of administrator email addresses; create and confirm those users in
Supabase Auth before adding them to the list. Only these server-configured accounts can use the
separate administrator app.
In Supabase Auth URL configuration, set
the production Vercel URL as the Site URL and allow the relevant local/deployed redirect URLs.
Sign-up is available at `/signup`; it records the chosen role in the linked profile table. Review
ER requests at Supabase → Table Editor → `user_profiles`, and change only approved ER accounts to
`status = 'approved'`.

The backend exposes administrator-only review and approval routes; the email allowlist is never
configurable by a browser user. The main EMT/ER app does not expose the administrator interface.

### Vercel project layout

Deploy three Vercel projects, all from this same GitHub repository:

1. **EMT + ER app:** Root Directory `frontend`. Both portals share one deployment and use
   `/emt` and `/er`; the login page offers EMT and ER choices. Configure
   `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_URL`, and `VITE_WS_URL`.
2. **Admin app:** Root Directory `admin-web`. It is a standalone sign-in and ER-approval app with
   no public signup. Configure the same `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`, and set
   `VITE_API_URL` to the exact same Render backend URL as the main app.
3. **Backend:** one Render service connected to the same Supabase PostgreSQL database and Supabase
   Auth project. Set `ADMIN_USER_EMAILS` to the confirmed `gouthamrajendran06@gmail.com` account.
   Include both Vercel app origins in `CORS_ORIGINS` (comma-separated, no trailing slash).

The admin app’s sign-in email is prefilled with `gouthamrajendran06@gmail.com`, but authorization
is checked by the backend allowlist—not by the browser. Both Vercel apps use the same Supabase
Auth project and backend/database. Add both deployed origins (and local origins used for testing)
to Supabase Auth’s allowed redirect URLs.

Portal routes require Supabase email/password sign-in. The backend validates each access token with
Supabase, loads the linked profile, and enforces the profile role/status for API and WebSocket
connections. The browser anon/publishable key has no direct profile-table access because RLS is enabled.
The backend also enables row-level security on `cases` and `audit_logs`; the browser anon key cannot
read those tables directly. The backend connects with its private PostgreSQL connection string.
