Follow-up question audio, one file per language and question: <lang>/<question_id>.mp3
(e.g. ta/ask_avpu.mp3, hi/ask_avpu.mp3, en/ask_avpu.mp3, en/bay_ready.mp3).

Generate them all once (needs internet, no API key):
    cd backend && pip install -r requirements-dev.txt
    python scripts/generate_prompt_audio.py

When a file is missing, the phone speaks the question with its own Tamil / Hindi voice, and falls back
to the English version if it has no voice for that language.
