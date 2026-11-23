"""Shared tool plumbing: the call context, typed errors and idempotent execution."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.db import transaction
from setuhaul.log import bind, get_logger

log = get_logger("tools")


@dataclass(frozen=True)
class ToolContext:
    conn: sqlite3.Connection
    clock: Clock
    settings: Settings
    thread_id: str | None = None


class ToolError(Exception):
    """The tool was called with inputs it cannot act on (e.g. an unknown shipment)."""


def idem_key(tool: str, key: str) -> str:
    # Prefixed so tool-call keys can never collide with capacity-level or inbound keys.
    return f"tool:{tool}:{key}"


def run_idempotent[Out: BaseModel](
    ctx: ToolContext, tool: str, key: str, out_type: type[Out], fn: Callable[[], Out]
) -> Out:
    """Return the stored result for (tool, key) if this call already ran; else run, store, return.

    Tool errors are not stored, so a corrected retry with the same key can still succeed.
    """
    k = idem_key(tool, key)
    with bind(thread_id=ctx.thread_id, request_id=key):
        row = ctx.conn.execute(
            "SELECT result_json FROM idempotency WHERE idem_key = ?", (k,)
        ).fetchone()
        if row is not None and row[0] is not None:
            log.info("tool %s replayed", tool)
            return out_type.model_validate_json(row[0])
        result = fn()
        with transaction(ctx.conn):
            ctx.conn.execute(
                "INSERT INTO idempotency (idem_key, scope, result_json, created_at) "
                "VALUES (?, 'TOOL_CALL', ?, ?) ON CONFLICT(idem_key) DO NOTHING",
                (k, result.model_dump_json(), ctx.clock.now().isoformat()),
            )
        stored = ctx.conn.execute(
            "SELECT result_json FROM idempotency WHERE idem_key = ?", (k,)
        ).fetchone()
        log.info("tool %s ran", tool)
        return out_type.model_validate_json(stored[0])
