"""/analytics (round 3 WP2, D20): the Overview and Integrity screens and their JSON.

Read-only: each request opens its own connection to the working copy, switches it to
`PRAGMA query_only`, calls setuhaul.analytics and closes it. No route here can change a slot.
The passcode gate in app.py covers every path registered here.
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from setuhaul import analytics, db
from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.log import get_logger

log = get_logger("web.analytics")

SCREENS = ("overview", "integrity")


def register_analytics(
    app: FastAPI, settings: Settings, clock: Clock, results_dir: Path | None = None
) -> None:
    """Add GET /analytics, /api/analytics/overview and /api/analytics/integrity to `app`."""

    @app.get("/analytics")
    def analytics_page() -> HTMLResponse:
        page = resources.files("setuhaul.web").joinpath("static", "analytics.html")
        return HTMLResponse(page.read_text(encoding="utf-8"))

    @app.get("/api/analytics/{screen}")
    def analytics_screen(
        screen: str, facility_id: str = analytics.DEFAULT_FACILITY
    ) -> dict[str, Any]:
        if screen not in SCREENS:
            raise HTTPException(404, f"unknown analytics screen {screen}")
        conn = db.connect(settings.working_db)
        try:
            conn.execute("PRAGMA query_only = ON")  # belt and braces: analytics never writes
            if screen == "overview":
                return analytics.overview(
                    conn, clock.now(), settings, results_dir=results_dir, facility_id=facility_id
                )
            return analytics.integrity(conn, clock.now(), settings, results_dir=results_dir)
        except analytics.UnknownFacility:
            log.info("analytics: unknown facility %s", facility_id)
            raise HTTPException(404, f"unknown facility {facility_id}") from None
        finally:
            conn.close()
