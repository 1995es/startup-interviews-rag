"""How every command-line script runs: its `main` is wrapped in
`cli_entrypoint`. Lives outside `interfaces/` so that `utils/` can share it
without depending on the driving adapters."""

import faulthandler
import functools
import logging
import sys
from collections.abc import Callable

from startup_interviews_rag.domain.errors import StartupInterviewsRagError


class _Formatter(logging.Formatter):
    """`[HH:MM:SS] message`, with the level in front of warnings and errors."""

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        if record.levelno < logging.WARNING:
            return line
        stamp, _, message = line.partition(" ")
        return f"{stamp} {record.levelname}: {message}"


def configure_logging() -> None:
    """`[HH:MM:SS] message` on stdout, one line per record."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_Formatter("[%(asctime)s] %(message)s", "%H:%M:%S"))
    root = logging.getLogger("startup_interviews_rag")
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    root.propagate = False


def cli_entrypoint(func: Callable[[], None]) -> Callable[[], None]:
    """Decorates a command's `main`: configures logging when the command
    runs (not on import) and turns expected failures into a one-line error
    instead of a traceback. faulthandler makes a native crash (CTranslate2
    segfault) print the Python stack instead of dying silently."""

    @functools.wraps(func)
    def wrapper() -> None:
        faulthandler.enable()
        configure_logging()
        try:
            func()
        except StartupInterviewsRagError as exc:
            sys.exit(f"ERROR: {exc}")

    return wrapper
