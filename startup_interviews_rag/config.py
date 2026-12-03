import os
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from dotenv import find_dotenv, load_dotenv

from startup_interviews_rag.domain.errors import StartupInterviewsRagError


class ConfigError(StartupInterviewsRagError):
    pass


@dataclass(frozen=True)
class Settings:
    """Runtime configuration. Folders are relative to the working directory
    (the project root when run through `poetry run`)."""

    llm_provider: str = "anthropic"
    llm_model: str | None = None  # None: the provider's default model
    anthropic_api_key: str | None = None
    openrouter_api_key: str | None = None
    hf_token: str | None = None
    audio_dir: Path = Path("audio")
    transcripts_dir: Path = Path("transcripts")
    meta_dir: Path = Path("meta")
    numbered_transcripts_dir: Path = Path("numbered_transcripts")
    segments_dir: Path = Path("segments")
    chunks_dir: Path = Path("chunks")
    qdrant_url: str = "http://localhost:6333"  # docker-compose.yml
    qdrant_collection: str = "itnig_chunks"
    # Stage 4: the answer and the API (docs/answering.md)
    answer_model: str | None = None  # None: the provider's default model
    answer_effort: str = "low"
    retrieval_k: int = 8
    rate_limit_per_minute: int = 5
    daily_question_limit: int = 300
    max_body_bytes: int = 64_000
    # The API reads X-Forwarded-For only from these addresses (the proxy).
    trusted_proxies: str = "127.0.0.1"

    @classmethod
    def from_env(cls) -> Self:
        """Reads the environment plus the nearest .env. Values in .env win
        over the shell, so a stale exported key cannot shadow it."""
        dotenv = find_dotenv(usecwd=True)
        if dotenv:
            load_dotenv(dotenv, override=True)
        env = os.environ.get
        return cls(
            llm_provider=(env("LLM_PROVIDER") or "anthropic").strip().lower(),
            llm_model=env("LLM_MODEL") or None,
            anthropic_api_key=env("ANTHROPIC_API_KEY") or None,
            openrouter_api_key=env("OPENROUTER_API_KEY") or None,
            hf_token=env("HF_TOKEN") or None,
            qdrant_url=env("QDRANT_URL") or cls.qdrant_url,
            answer_model=env("ANSWER_MODEL") or None,
            answer_effort=(env("ANSWER_EFFORT") or cls.answer_effort).strip().lower(),
            retrieval_k=_int(env, "RETRIEVAL_K", cls.retrieval_k),
            rate_limit_per_minute=_int(env, "RATE_LIMIT_PER_MINUTE", cls.rate_limit_per_minute),
            daily_question_limit=_int(env, "DAILY_QUESTION_LIMIT", cls.daily_question_limit),
            max_body_bytes=_int(env, "MAX_BODY_BYTES", cls.max_body_bytes),
            trusted_proxies=env("TRUSTED_PROXIES") or cls.trusted_proxies,
        )


def _int(env, var: str, default: int) -> int:
    """A positive integer from the environment, or `default` when it is empty."""
    raw = env(var)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{var} must be an integer, not '{raw}'.") from None
    if value < 1:
        raise ConfigError(f"{var} must be 1 or more, not {value}.")
    return value
