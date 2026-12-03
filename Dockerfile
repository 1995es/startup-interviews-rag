# The API of stage 4 (docs/deployment.md). It installs only the main and api
# groups of poetry.lock, with the CPU wheels of torch (see pyproject.toml).

FROM python:3.12-slim AS build
# Fewer parallel downloads: the CUDA wheels are large, and a broken download
# stops the install.
ENV PIP_NO_CACHE_DIR=1 \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_INSTALLER_MAX_WORKERS=4
RUN pip install "poetry==2.5.1"
WORKDIR /app
COPY pyproject.toml poetry.lock README.md LICENSE ./
# The dependencies first, so a code change does not install them again. The
# cache mount keeps the downloads of a failed build for the next one.
# Only what stage 4 needs: main + api.
# Not installed: transcription (stage 1, WhisperX) and dev (tests, ruff).
RUN --mount=type=cache,target=/root/.cache/pypoetry poetry install --only main,api --no-root
COPY startup_interviews_rag ./startup_interviews_rag
RUN --mount=type=cache,target=/root/.cache/pypoetry poetry install --only main,api

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH \
    HF_HOME=/hf-cache
WORKDIR /app
COPY --from=build /app /app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=10m --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"
# One worker: each worker loads its own BGE-M3. The app reads X-Forwarded-For
# itself (TRUSTED_PROXIES), so Uvicorn does not.
CMD ["uvicorn", "startup_interviews_rag.interfaces.api.app:create_app", "--factory", \
     "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]
