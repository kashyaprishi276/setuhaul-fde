"""Routes for round 3 WP4: the booking timeline (`/timeline`, `GET /api/timeline`) and the ETA
what-if page (`/whatif`, whose data is `GET /api/feasibility?eta=` in web/app.py). Read-only.
Registered by one line in web/app.py create_app; the passcode gate there covers every path."""

from __future__ import annotations

from importlib import resources
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse

from setuhaul import db
from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.log import bind, get_logger
from setuhaul.web import timeline

log = get_logger("web.timeline")

SESSION_COOKIE = "sh_sid"  # same cookie as web/app.py: web threads are WEB-<sid8>-DRVnnn


def _page(name: str) -> HTMLResponse:
    page = resources.files("setuhaul.web").joinpath("static", name)
    return HTMLResponse(page.read_text(encoding="utf-8"))


def register_timeline(app: FastAPI, settings: Settings, clock: Clock) -> None:
    @app.get("/timeline")
    def timeline_page() -> HTMLResponse:
        return _page("timeline.html")

    @app.get("/whatif")
    def whatif_page() -> HTMLResponse:
        return _page("whatif.html")

    @app.get("/api/timeline")
    def timeline_api(
        request: Request, appointment_id: str | None = None, shipment_id: str | None = None
    ) -> dict[str, Any]:
        """Ordered events for one booking or one shipment's hand-off, from stored rows."""
        if (appointment_id is None) == (shipment_id is None):
            raise HTTPException(422, "give exactly one of appointment_id or shipment_id")
        conn = db.connect(settings.working_db)
        try:
            with bind(shipment_id=shipment_id, request_id=appointment_id):
                body = timeline.build(
                    conn,
                    shipment_id=shipment_id,
                    appointment_id=appointment_id,
                    sid=request.cookies.get(SESSION_COOKIE),
                )
                log.info("timeline built events=%d", len(body["events"]))
        except KeyError:
            raise HTTPException(404, f"unknown {appointment_id or shipment_id}") from None
        finally:
            conn.close()
        return {**body, "now": clock.now().isoformat(timespec="seconds")}
