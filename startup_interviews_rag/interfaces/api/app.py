"""The HTTP API (step 4.4 of docs/answering.md): `POST /api/chat` streams
an answer in the AI SDK UI message stream protocol, and `GET /api/health`
tells when the API is ready.

Start it with one worker, because each worker loads its own BGE-M3:

    uvicorn startup_interviews_rag.interfaces.api.app:create_app --factory

The error bodies are plain Spanish text: the web shows them as they are.
"""

import json
import logging
import threading
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from startup_interviews_rag import container
from startup_interviews_rag.application.use_cases.answer_question import AnswerQuestion
from startup_interviews_rag.config import Settings
from startup_interviews_rag.domain.answering import ChatMessage, QuestionError, check_question
from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.entrypoint import configure_logging
from startup_interviews_rag.interfaces.api import ui_stream
from startup_interviews_rag.interfaces.api.limits import DailyLimit, RateLimiter

log = logging.getLogger(__name__)

# The warm-up tries again after a failure. The delay doubles after each
# failure, from WARM_UP_FIRST_DELAY_S to WARM_UP_MAX_DELAY_S.
WARM_UP_FIRST_DELAY_S = 5.0
WARM_UP_MAX_DELAY_S = 300.0

# Spanish data. English glosses: the request is too large; the request is not
# valid; the question is empty or longer than 500 characters; too many
# questions in a row, wait one minute; the daily limit is reached, come back
# tomorrow; the search is starting, try again in some seconds; the search is
# not available now, try again later; the search in the interviews failed;
# the answer did not finish.
MESSAGES = {
    "too_large": "La petición es demasiado grande.",
    "bad_request": "La petición no es válida.",
    "question": "La pregunta está vacía o supera los 500 caracteres.",
    "rate": "Has hecho demasiadas preguntas seguidas. Espera un minuto y vuelve a probar.",
    "daily": "Hemos llegado al límite de preguntas de hoy. Vuelve mañana.",
    "not_ready": "El buscador se está iniciando. Prueba de nuevo en unos segundos.",
    "unavailable": "El buscador no está disponible ahora mismo. Inténtalo más tarde.",
    "search_failed": "No he podido buscar en las entrevistas. Inténtalo de nuevo.",
    "stream_failed": "No he podido terminar la respuesta. Inténtalo de nuevo.",
}


class BodyTooLarge(Exception):
    pass


def create_app(
    settings: Settings | None = None, answer_question: AnswerQuestion | None = None
) -> FastAPI:
    """The API. Tests give `answer_question` with fakes; without it, the
    container builds the real use case."""
    configure_logging()
    settings = settings or Settings.from_env()
    use_case = answer_question or container.answer_question(settings)
    ready = threading.Event()
    failed = threading.Event()
    stopped = threading.Event()

    def warm_up() -> None:
        """Loads the embedding model. After a failure (no network for the
        first download, no disk space), it waits and tries again until the
        load succeeds or the server stops. Each failure writes one ERROR log
        line that starts with "the warm-up failed", for the monitoring."""
        delay = WARM_UP_FIRST_DELAY_S
        attempt = 1
        while not stopped.is_set():
            try:
                use_case.warm_up()
            except Exception:  # noqa: BLE001 - the API stays up, says 503 and tries again
                failed.set()
                log.exception(
                    "the warm-up failed (attempt %d); next attempt in %.0f s", attempt, delay
                )
                if stopped.wait(delay):
                    return
                delay = min(delay * 2, WARM_UP_MAX_DELAY_S)
                attempt += 1
                continue
            failed.clear()
            ready.set()
            log.info("the embedding model is loaded; the API is ready (attempt %d)", attempt)
            return

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # The server accepts requests during the load, so /api/health can say 503.
        threading.Thread(target=warm_up, name="warm-up", daemon=True).start()
        yield
        stopped.set()

    app = FastAPI(title="startup-interviews-rag", lifespan=lifespan, docs_url=None, redoc_url=None)
    trusted = [h.strip() for h in settings.trusted_proxies.split(",") if h.strip()]
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=trusted)
    rate = RateLimiter(settings.rate_limit_per_minute)
    daily = DailyLimit(settings.daily_question_limit)

    @app.get("/api/health")
    def health() -> JSONResponse:
        if ready.is_set():
            return JSONResponse({"status": "ok"})
        status = "unavailable" if failed.is_set() else "loading"
        return JSONResponse({"status": status}, status_code=503)

    @app.post("/api/chat")
    async def chat(request: Request):
        try:
            body = await _read_body(request, settings.max_body_bytes)
        except BodyTooLarge:
            return _error(413, "too_large")
        try:
            question, history = parse_chat(body)
        except ValueError:
            return _error(400, "bad_request")
        try:
            question = check_question(question)
        except QuestionError:
            return _error(400, "question")
        client = request.client.host if request.client else "unknown"
        if not rate.allow(client):
            return _error(429, "rate")
        if not ready.is_set():
            return _error(503, "unavailable" if failed.is_set() else "not_ready")
        if not daily.take():
            return _error(503, "daily")
        try:
            answer = await run_in_threadpool(use_case.execute, question, history)
        except StartupInterviewsRagError as exc:
            log.warning("the retrieval failed: %s", ascii(str(exc)))
            return _error(503, "search_failed")

        events = ui_stream.encode(
            message_id=f"msg-{uuid.uuid4().hex}",
            sources=[s.to_public_dict() for s in answer.sources],
            deltas=answer.deltas,
            error_text=MESSAGES["stream_failed"],
        )
        return StreamingResponse(
            in_threadpool(events), media_type=ui_stream.MEDIA_TYPE, headers=ui_stream.HEADERS
        )

    return app


def parse_chat(body: bytes) -> tuple[str, list[ChatMessage]]:
    """The question and the history of a `useChat` request. Each message
    has a role and a list of parts; the text parts make its text. Raises
    ValueError when the last message is not a user message."""
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("the body is not JSON") from None
    messages = data.get("messages") if isinstance(data, dict) else None
    if not isinstance(messages, list):
        raise ValueError("the body has no messages")
    parsed = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in ("user", "assistant"):
            continue
        parts = message.get("parts") if isinstance(message.get("parts"), list) else []
        text = "".join(
            p["text"]
            for p in parts
            if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str)
        )
        parsed.append(ChatMessage(message["role"], text))
    if not parsed or parsed[-1].role != "user":
        raise ValueError("the last message is not a user message")
    return parsed[-1].text, parsed[:-1]


async def in_threadpool(iterator: Iterator[str]) -> AsyncIterator[str]:
    """Reads a blocking iterator in the thread pool. When the client goes
    away, Starlette closes this generator, and it closes the iterator."""
    try:
        async for item in iterate_in_threadpool(iterator):
            yield item
    finally:
        close = getattr(iterator, "close", None)
        if close:
            close()


async def _read_body(request: Request, limit: int) -> bytes:
    """The body, read in parts, so a large body stops at `limit` bytes."""
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > limit:
        raise BodyTooLarge
    body = bytearray()
    async for part in request.stream():
        body.extend(part)
        if len(body) > limit:
            raise BodyTooLarge
    return bytes(body)


def _error(status: int, key: str) -> PlainTextResponse:
    return PlainTextResponse(MESSAGES[key], status_code=status)
