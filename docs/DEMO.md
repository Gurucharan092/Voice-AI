# GoldenHour Voice – Demo Kit

Everything needed to run the 3-minute live demo, rehearse it, and recover if something breaks.
Roles: **Member 2 = paramedic** (phone, `/emt`), **Member 1 = ER doctor** (laptop on projector, `/er`).

---

## 1. The night before

- [ ] `cd backend && python -m pytest -q` passes
- [ ] `bash scripts/run_phase9.sh` done; numbers from `test-audio/summary.json` copied into the deck
- [ ] Follow-up audio generated: `python scripts/generate_prompt_audio.py` (check `frontend/public/prompts/ta/ask_avpu.mp3` plays)
- [ ] SMS gateway working (`docs/SMS_GATEWAY.md`): Android phone forwarding to the current tunnel link, `VITE_ER_SMS_NUMBER` set to its number, one test SMS seen on the board
- [ ] Demo phone: Chrome updated, volume at max, Do Not Disturb on, auto-lock off, screen brightness max
- [ ] Backup video recorded (shot list in section 5) and copied to the laptop desktop and a USB stick
- [ ] Rehearsed the script below 5 times, at least once on the phone hotspot only

## 2. Thirty minutes before

1. Start the backend: `cd backend && source .venv/bin/activate && uvicorn app.main:app --host 0.0.0.0 --port 8000`
2. Start a fresh database so old test cases are not on the board: stop the backend, rename `backend/goldenhour.db` to `goldenhour-old.db`, start it again
3. Start the frontend: `cd frontend && npm run dev -- --host`
4. Start the tunnel: `cloudflared tunnel --url http://localhost:5173` and open the printed URL + `/emt` on the phone
5. Laptop: open `/er` full screen on the projector and click **Enable Chime**
6. Phone: tap the screen once (unlocks audio), allow the microphone
7. Dry run with a whispered handover; then clear it the same way as step 2
8. Speaker ready with an ambulance siren clip at the volume you tested in Phase 9

## 3. The 3-minute script

| # | Who | Action | What the audience sees |
|---|---|---|---|
| 1 | Member 1 | "Every day, ambulances arrive at Indian ERs with nobody warned. Here's a paramedic in a moving 108 ambulance." Start the siren. | Empty ER board on the projector |
| 2 | Member 2 | Hold the screen and say the handover in section 4, line A | Phone shows "Transcribing..." |
| 3 | Phone | Reads the numbers back: "Heard: 48 year male, BP 90 over 60, pulse 118, SpO2 94, arriving in 7 minutes", then asks "Correct?" in Tamil | ER board chimes: English ATMIST card, ESI 1, NEWS2 with rule trace, checklist: ECG, cath lab alert, IV bolus, and an amber "waiting for paramedic to confirm read-back" bar |
| 3b | Member 2 | Taps **Say it / correct it** and says line R ("Sari, correct") | ER bar turns green: "Vitals confirmed by paramedic (voice)". Member 1: "Over a siren, speech-to-text can mishear 122 as 120. The paramedic confirms every number by voice before the ER acts on it." |
| 3c | Phone | Asks the consciousness question in Tamil | |
| 4 | Member 2 | Answers by voice, line B | AVPU fills in on the card; NEWS2 updates |
| 5 | Member 1 | Points at the rule trace: "The AI only transcribes and extracts. These numbers come from fixed NEWS2 and ESI rules, so every score can be audited." Taps **Bay Ready – Bay 2** | Phone plays the confirmation and shows BAY 2 READY full screen |
| 6 | Member 2 | Taps **En-Route Update** and says line C | New row in the vitals timeline; SBP drops to 78, NEWS2 rises |
| 7 | Member 2 | Turns off Wi-Fi and mobile data (**not** airplane mode: that also blocks SMS). Says line D | Phone shows the 2G SMS card with the packet; one tap opens the SMS app; send |
| 8 | Member 1 | Nothing: the Android gateway forwards it (backup: **Paste SMS**) | Seconds later the same case updates, marked "via SMS"; no duplicate card |
| 9 | Member 1 | Close: "Twenty seconds from voice to a ready bay, in the paramedic's own language, even on 2G." | Stop the siren |

## 4. Paramedic lines (read exactly)

**A – first handover (Tamil-English)**
> 48-year-old male, severe chest pain 30 minutes-aa irukku, heavy sweating, BP 90 by 60, pulse 118,
> SpO2 94, aspirin kuduthutom, 7 minutes-la vandhuduvom.

**R – reply to the read-back**
> Sari, correct.

(To show a correction instead: "Illa, pulse 128." The card updates and the phone says "Corrected: Pulse 128.")

**B – answer to the consciousness question**
> Alert-aa irukkaar, pesuraar.

(If the phone asks a different question, answer it plainly: onset "30 minutes", allergies "allergy edhuvum illa",
breathing "RR 22".)

**C – en-route update**
> BP 78 by 50 aachu, saline start pannitom.

**D – offline update (no data)**
> Use the **chips** instead of speaking: tap SBP and type 76, then open the SMS card. Speech-to-text needs
> the network, so in a real dead zone the paramedic corrects the last numbers by tap and sends the packet.

**Hindi alternative for A** (if a judge asks for Hindi)
> 54 male, seene mein tez dard 25 minute se hai, paseena aa raha hai, BP 88 by 58, pulse 122, SpO2 93,
> aspirin de diya, 6 minute mein pahunch rahe hain.

## 5. Backup video (90 seconds)

Record the screen of the laptop (QuickTime → New Screen Recording) with the phone mirrored beside it, or
film both with a second phone. Shots, in order: line A spoken → card appears → question and answer →
Bay Ready plays on the phone → update row → SMS packet → card marked "via SMS". Add captions for the
spoken lines. Keep it under 90 seconds.

## 6. If something breaks

| Problem | Do this |
|---|---|
| Venue Wi-Fi slow or blocked | Switch laptop and phone to the hotspot; the tunnel URL stays the same |
| Phone says "Server is slow but reachable" | Wait 5 s and look at the board: the case is often already there. Otherwise say line A again |
| Groq rate limit / outage | Nothing to do: Gemini takes over automatically (checked by `failover_check.py`) |
| No sound from the phone | The question text is on screen: read it out and answer it; turn the volume up for Bay Ready |
| Microphone blocked | Phone settings → Chrome → Microphone → allow; or type line A into the "Or type handover" box on `/emt` |
| SMS does not arrive | Check the gateway app's log; otherwise copy the packet and use **Paste SMS** on the board |
| Tunnel dies | Restart `cloudflared`, open the new URL on the phone |
| Nothing works | Play the backup video and walk through the rule trace on a screenshot |
