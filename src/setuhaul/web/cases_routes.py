"""Routes for round 6 WP8 (D26): the human review page `/cases` and its read-only JSON.

  GET /cases                      the page (portal shell, its own colour)
  GET /api/cases?tab=&reviewer=   the queue: open | mine | resolved, KPI tiles, reviewers
  GET /api/cases/count            the sidebar badge (open, urgent, unassigned)
  GET /api/cases/{handoff_id}     one case: trip, hand-off record, chat, ranked slots, history;
                                  `eta=HH:MM` re-runs the slots for a typed gate time

Every route here opens its own connection in PRAGMA query_only: nothing on this page can change a
row (the actions come in checkpoint 2). No LLM call. Registered by one line in web/app.py
create_app; the passcode gate there covers every path.
"""

from __future__ import annotations

from importlib import resources
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse

from setuhaul import db
from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.log import bind, get_logger
from setuhaul.web import cases

log = get_logger("web.cases")

SESSION_COOKIE = "sh_sid"  # same cookie as web/app.py: web threads are WEB-<sid8>-DRVnnn


def register_cases(app: FastAPI, settings: Settings, clock: Clock) -> None:
    def read_only():
        conn = db.connect(settings.working_db)
        conn.execute("PRAGMA query_only = ON")  # this page's reads never write
        return conn

    @app.get("/cases")
    def cases_page() -> HTMLResponse:
        page = resources.files("setuhaul.web").joinpath("static", "cases.html")
        return HTMLResponse(page.read_text(encoding="utf-8"))

    @app.get("/api/cases")
    def cases_queue(tab: str = "open", reviewer: str | None = None) -> dict[str, Any]:
        conn = read_only()
        try:
            return cases.queue(conn, clock.now(), tab, reviewer)
        except cases.UnknownReviewer as exc:
            raise HTTPException(422, f"unknown reviewer: {exc}") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        finally:
            conn.close()

    @app.get("/api/cases/count")
    def cases_count() -> dict[str, Any]:
        conn = read_only()
        try:
            return {"now": clock.now().isoformat(), **cases.count(conn)}
        finally:
            conn.close()

    @app.get("/api/cases/{handoff_id}")
    def case_view(handoff_id: str, request: Request, eta: str | None = None) -> dict[str, Any]:
        conn = read_only()
        try:
            with bind(request_id=handoff_id):
                body = cases.case_view(
                    conn,
                    handoff_id,
                    clock.now(),
                    settings,
                    request.cookies.get(SESSION_COOKIE),
                    eta,
                )
                log.info("case view shipment=%s", body["case"]["shipment_id"])
                return body
        except KeyError:
            raise HTTPException(404, f"unknown case {handoff_id}") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        finally:
            conn.close()
