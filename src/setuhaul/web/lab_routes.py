"""The "Break it yourself" lab (round 3 WP3): `/lab`, `POST /api/lab/race` and
`GET /api/lab/runs/latest`.

Every race runs on a throwaway copy of the working DB (`setuhaul.lab.runner`), never on the demo DB
itself. One run at a time (409 while busy), at most 50 drivers, bounded by a timeout (504).
The passcode gate in `create_app` covers these paths like every other page.
"""

from __future__ import annotations

from importlib import resources
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.lab.runner import LabBusy, LabRunner, LabTimeout, LabUnavailable
from setuhaul.log import bind, get_logger

log = get_logger("web.lab")


class LabRaceIn(BaseModel):
    drivers: Literal[10, 20, 50] = 10
    mode: Literal["race", "duplicates"] = "race"


def register_lab(app: FastAPI, settings: Settings, clock: Clock) -> LabRunner:
    """Add the lab page and its two endpoints to `app`. The runner is also on `app.state.lab`."""
    runner = LabRunner(settings.working_db, settings, clock)
    app.state.lab = runner

    @app.get("/lab")
    def lab_page() -> HTMLResponse:
        page = resources.files("setuhaul.web").joinpath("static", "lab.html")
        return HTMLResponse(page.read_text(encoding="utf-8"))

    @app.post("/api/lab/race")
    def lab_race(body: LabRaceIn) -> dict[str, Any]:
        """Fire `drivers` concurrent drivers (or duplicate messages) at one free slot on a
        throwaway copy of the working DB, then check the 7 invariants. Never touches the demo DB."""
        with bind(request_id=f"lab-{body.mode}-{body.drivers}"):
            try:
                return runner.run(body.mode, body.drivers)
            except LabBusy:
                raise HTTPException(409, "A lab run is already in progress. Try again.") from None
            except LabUnavailable as e:
                raise HTTPException(409, str(e)) from None
            except LabTimeout:
                raise HTTPException(504, "The lab run did not finish in time.") from None
            except ValueError as e:  # over the configured driver cap
                raise HTTPException(422, str(e)) from None

    @app.get("/api/lab/runs/latest")
    def lab_latest() -> dict[str, Any]:
        """The last finished run, from memory only (gone after a restart)."""
        latest = runner.latest()
        if latest is None:
            raise HTTPException(404, "No lab run yet.")
        return latest

    return runner
