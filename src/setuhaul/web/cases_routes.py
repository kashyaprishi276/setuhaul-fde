"""Routes for round 6 WP8 (D26): the human review page `/cases` and its read-only JSON.

  GET /cases                      the page (portal shell, its own colour)
  GET /api/cases?tab=&reviewer=   the queue: open | mine | resolved, KPI tiles, reviewers
  GET /api/cases/count            the sidebar badge (open, urgent, unassigned)
  GET /api/cases/{handoff_id}     one case: trip, hand-off record, chat, ranked slots, history;
                                  `eta=HH:MM` re-runs the slots for a typed gate time
  POST /api/cases/{handoff_id}/{take|release|book|message|resolve|reescalate}
                                  a reviewer action (setuhaul.casework): Idempotency-Key header,
                                  BEGIN IMMEDIATE, audited in case_actions
  GET /api/driver/messages        coordinator messages for the Driver app's own thread (poll)

Every GET opens its own connection in PRAGMA query_only. Only the POST writes, through casework
(bookings through capacity.hold_option / confirm_hold). No LLM call. Registered by one line in
web/app.py create_app; the passcode gate there covers every path.
"""

from __future__ import annotations

from importlib import resources
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from setuhaul import casework, db
from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.log import bind, get_logger
from setuhaul.web import cases
from setuhaul.web import feasibility_view as views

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

    @app.post("/api/cases/{handoff_id}/{action}")
    async def case_action(
        handoff_id: str,
        action: str,
        request: Request,
        idempotency_key: str | None = Header(default=None),
    ) -> JSONResponse:
        """take | release | book | message | resolve | reescalate (casework.run). Body: JSON with
        `reviewer` and the action's fields. 200 done (replayed: true for a repeated key and body),
        400 no key, 404 unknown case or action, 409 state or key conflict, 422 bad input."""
        try:
            raw = await request.json()
        except ValueError:
            raw = None
        if not isinstance(raw, dict):
            return JSONResponse({"error": "The body must be a JSON object."}, status_code=400)
        body = {k: v for k, v in raw.items() if k != "reviewer"}
        conn = db.connect(settings.working_db)
        try:
            try:
                done = casework.run(
                    conn,
                    action,
                    handoff_id,
                    raw.get("reviewer"),
                    body,
                    idempotency_key,
                    clock,
                    settings,
                )
            except casework.CaseError as exc:
                log.info("case %s %s refused: %s", handoff_id, action, exc.message)
                return JSONResponse({"error": exc.message, **exc.extra}, status_code=exc.status)
            row = cases.case_row(conn, handoff_id, clock.now())
        finally:
            conn.close()
        return JSONResponse(
            {
                "action": done.action,
                "action_id": done.action_id,
                "replayed": done.replayed,
                "result": done.result,
                "case": row,
            }
        )

    @app.get("/api/driver/messages")
    def driver_messages(
        request: Request,
        driver_id: str = Query(pattern=r"^DRV\d{3}$"),
        after: str | None = None,
    ) -> dict[str, Any]:
        """Coordinator messages (D26) in this browser session's own web thread for the driver,
        oldest first, after the message id `after`. The Driver app polls it. Read-only."""
        thread_id = views.web_thread_id(request.cookies.get(SESSION_COOKIE), driver_id)
        conn = read_only()
        try:
            msgs = cases.coordinator_messages(conn, thread_id, after)
        finally:
            conn.close()
        return {"now": clock.now().isoformat(), "thread_id": thread_id, "messages": msgs}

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
