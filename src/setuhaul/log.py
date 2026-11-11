"""JSON structured logging with contextvar-bound fields. Standard library only.

Named `log` (not `logging`) so it never shadows the stdlib module.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, TextIO

_context: ContextVar[dict[str, Any]] = ContextVar("setuhaul_log_context")

_HANDLER_NAME = "setuhaul-json"
ROOT_LOGGER = "setuhaul"


def current_context() -> dict[str, Any]:
    return dict(_context.get({}))


@contextmanager
def bind(**fields: Any) -> Iterator[None]:
    """Attach fields (thread_id, shipment_id, request_id, ...) to every log line in this block."""
    token = _context.set({**_context.get({}), **fields})
    try:
        yield
    finally:
        _context.reset(token)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        payload.update(_context.get({}))
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure(level: str | int = "INFO", stream: TextIO | None = None) -> None:
    """Install one JSON handler on the `setuhaul` logger. Safe to call repeatedly."""
    logger = logging.getLogger(ROOT_LOGGER)
    for h in list(logger.handlers):
        if h.get_name() == _HANDLER_NAME:
            logger.removeHandler(h)
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False


def get_logger(name: str) -> logging.Logger:
    if name != ROOT_LOGGER and not name.startswith(ROOT_LOGGER + "."):
        name = f"{ROOT_LOGGER}.{name}"
    return logging.getLogger(name)
