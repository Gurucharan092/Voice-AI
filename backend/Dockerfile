FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # Where the local Whisper model is stored (baked into the image in local-AI mode)
    HF_HOME=/models/hf

WORKDIR /app

COPY requirements.txt requirements-local.txt ./
RUN pip install -r requirements.txt

# Local-AI mode (docker-compose.local-ai.yml sets LOCAL_AI=true): install faster-whisper and
# download the Whisper model at build time, so the app never needs the internet or a key to
# transcribe. Default builds skip this step and stay small.
ARG LOCAL_AI=false
ARG LOCAL_WHISPER_MODEL=small
RUN if [ "$LOCAL_AI" = "true" ]; then \
      pip install -r requirements-local.txt && \
      python -c "from faster_whisper import WhisperModel; WhisperModel('$LOCAL_WHISPER_MODEL', device='cpu', compute_type='int8')"; \
    fi

COPY app ./app

# SQLite lives on a volume so cases survive `docker compose restart`.
RUN mkdir -p /data
EXPOSE 8006

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=6 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8006/health', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8006"]
