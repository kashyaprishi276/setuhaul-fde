"""Hosted demo (decision D12): a driver chat and a live dock board over one working copy.

Every request opens its own connection, so concurrent chats race through capacity.py's
BEGIN IMMEDIATE transactions exactly as in the integrity proof. The clock is the real system clock
and the working copy's dates are moved so the 4 Aug 2026 snapshot falls on today (D23,
`setuhaul.demo_time`); SETUHAUL_DEMO_TIME_MODE=snapshot brings back the old clock that starts at
4 Aug 10:15 and runs. Either way holds really expire.
"""

from __future__ import annotations

import hashlib
import hmac
import threading
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from importlib import resources
from typing import Any, Literal
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from setuhaul import db, demo_time
from setuhaul.clock import Clock, SimulatedClock
from setuhaul.config import Settings
from setuhaul.contracts import LLMClient
from setuhaul.log import bind, get_logger
from setuhaul.web import board as board_queries
from setuhaul.web import feasibility_view as views
from setuhaul.web.analytics_routes import register_analytics
from setuhaul.web.cases_routes import register_cases
from setuhaul.web.lab_routes import register_lab
from setuhaul.web.shipments_routes import register_shipments
from setuhaul.web.timeline_routes import register_timeline

log = get_logger("web")

PASS_COOKIE = "sh_pass"
SESSION_COOKIE = "sh_sid"
OPEN_PATHS = frozenset({"/login", "/healthz"})
DEFAULT_FACILITY = "FAC-JAI-01"


class ChatIn(BaseModel):
    driver_id: str = Field(pattern=r"^DRV\d{3}$")
    text: str = Field(min_length=1, max_length=1000)
    client_msg_id: str = Field(min_length=8, max_length=64)  # resent on retry → idempotent
    input_mode: Literal["text", "voice"] = "text"  # D18: a label for the trace, nothing else
    # D25: the load the driver picked in the Driver app (/driver?shipment=…, or a load button).
    # Identify uses it only to tell the driver's own live shipments apart; code checks it.
    shipment_id: str | None = Field(default=None, pattern=r"^SHP\d{4,6}$")


def _default_llm_factory(settings: Settings) -> LLMClient:
    from setuhaul.agent.anthropic_llm import AnthropicLLM  # imported lazily: needs an API key

    return AnthropicLLM(settings)


def _page(name: str) -> HTMLResponse:
    return HTMLResponse(
        resources.files("setuhaul.web").joinpath("static", name).read_text(encoding="utf-8")
    )


def _session_page(name: str, request: Request) -> HTMLResponse:
    """A page that starts the demo session (sh_sid) if the browser has none, so two Driver tabs
    opened side by side share one session instead of each minting its own (round 3 WP1 find)."""
    resp = _page(name)
    if not request.cookies.get(SESSION_COOKIE):
        resp.set_cookie(SESSION_COOKIE, uuid.uuid4().hex, httponly=True, samesite="lax")
    return resp


def _moved(path: str, request: Request) -> RedirectResponse:
    q = request.url.query
    return RedirectResponse(f"{path}?{q}" if q else path, status_code=308)


def _pass_token(passcode: str) -> str:
    return hashlib.sha256(f"setuhaul-demo:{passcode}".encode()).hexdigest()


def create_app(
    settings: Settings | None = None,
    clock: Clock | None = None,
    llm_factory: Callable[[Settings], LLMClient] = _default_llm_factory,
) -> FastAPI:
    s = settings or Settings.from_env()
    clk = clock or demo_time.demo_clock(s)
    reset_lock = threading.Lock()
    turns: dict[str, int] = {}
    llm_holder: dict[str, LLMClient] = {}
    data = {"shift_days": 0}  # whole days the working copy was moved (D23)

    def build_working_db() -> None:
        """Fresh working copy (startup, Reset demo, day rollover); caller holds reset_lock."""
        _, data["shift_days"] = demo_time.prepare_demo_db(s, clk)
        turns.clear()

    def data_date() -> str:
        return (demo_time.SNAPSHOT_DATE + timedelta(days=data["shift_days"])).isoformat()

    def ensure_today() -> None:
        """System mode: if the real date has moved on since the copy was built (the machine stays up
        overnight), rebuild it for today, exactly as Reset demo does. The Fly health check polls
        /healthz every 15 s, so this happens just after midnight IST, never mid-demo."""
        if s.demo_time_mode != "system":
            return
        today = demo_time.local_date(clk, ZoneInfo(s.timezone)).isoformat()
        if today == data_date():
            return
        with reset_lock:
            if demo_time.local_date(clk, ZoneInfo(s.timezone)).isoformat() != data_date():
                build_working_db()
                log.info("day rollover: working copy rebuilt for %s", data_date())

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        with reset_lock:
            build_working_db()
        log.info("working copy ready (%s mode, data on %s)", s.demo_time_mode, data_date())
        yield

    app = FastAPI(title="SetuHaul driver exception service", lifespan=lifespan)

    def llm() -> LLMClient:
        if "llm" not in llm_holder:
            llm_holder["llm"] = llm_factory(s)
        return llm_holder["llm"]

    @app.middleware("http")
    async def passcode_gate(request: Request, call_next):
        if request.url.path == "/healthz" or request.url.path.startswith("/api/"):
            ensure_today()
        if s.demo_passcode and request.url.path not in OPEN_PATHS:
            token = request.cookies.get(PASS_COOKIE, "")
            if not hmac.compare_digest(token, _pass_token(s.demo_passcode)):
                if request.url.path.startswith("/api/"):
                    return JSONResponse({"error": "passcode required"}, status_code=401)
                return RedirectResponse("/login", status_code=303)
        return await call_next(request)

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {
            "ok": True,
            "now": clk.now().isoformat(),
            "model": s.llm_model,
            "time_mode": s.demo_time_mode,
            "data_date": data_date(),  # the seed snapshot's 4 Aug, moved to this date
        }

    @app.get("/login")
    def login_page() -> HTMLResponse:
        return _page("login.html")

    @app.post("/login")
    async def login(request: Request) -> Response:
        form = parse_qs((await request.body()).decode())
        given = (form.get("passcode") or [""])[0]
        if s.demo_passcode and hmac.compare_digest(given, s.demo_passcode):
            resp = RedirectResponse("/driver", status_code=303)
            resp.set_cookie(
                PASS_COOKIE,
                _pass_token(s.demo_passcode),
                httponly=True,
                samesite="lax",
                max_age=7 * 24 * 3600,
            )
            return resp
        return RedirectResponse("/login?bad=1", status_code=303)

    @app.get("/")
    def root() -> RedirectResponse:
        return RedirectResponse("/driver", status_code=303)

    # Round 4 (D24): one portal shell. /chat and /board keep working as redirects, query kept
    # (/chat?driver=DRV013 → /driver?driver=DRV013, /board?lens=1 → /docks?lens=1).
    @app.get("/driver")
    def driver_page(request: Request) -> HTMLResponse:
        return _session_page("driver.html", request)

    @app.get("/docks")
    def docks_page(request: Request) -> HTMLResponse:
        return _session_page("docks.html", request)

    @app.get("/chat")
    def chat_redirect(request: Request) -> RedirectResponse:
        return _moved("/driver", request)

    @app.get("/board")
    def board_redirect(request: Request) -> RedirectResponse:
        return _moved("/docks", request)

    @app.get("/how-it-works")
    def how_page() -> HTMLResponse:
        return _page("how.html")

    @app.get("/voice-check")
    def voice_check_page() -> HTMLResponse:
        page = resources.files("setuhaul.web").joinpath("static", "voice-check.html")
        return HTMLResponse(page.read_text(encoding="utf-8"))  # Devanagari test line

    @app.get("/api/feasibility")
    def feasibility_lens(
        shipment_id: str, request: Request, eta: str | None = None
    ) -> dict[str, Any]:
        """D17 X-Ray lens: code's verdict on every slot for one truck. Read-only. `eta=HH:MM`
        (round 3 WP4) re-runs it for a what-if gate time on the clock's day."""
        conn = db.connect(s.working_db)
        try:
            return views.lens(
                conn, shipment_id, clk.now(), s, request.cookies.get(SESSION_COOKIE), eta
            )
        except KeyError:
            raise HTTPException(404, f"unknown shipment {shipment_id}") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        finally:
            conn.close()

    @app.get("/api/thread/{thread_id}")
    def thread(thread_id: str, request: Request) -> dict[str, Any]:
        """thread_state of a web thread in the caller's own session only (handoff.md §3.3)."""
        sid = request.cookies.get(SESSION_COOKIE) or ""
        if not sid or not thread_id.startswith(f"WEB-{sid[:8]}-"):
            raise HTTPException(404, "unknown thread")
        conn = db.connect(s.working_db)
        try:
            view = views.thread_view(conn, thread_id)
        finally:
            conn.close()
        if view is None:
            raise HTTPException(404, "unknown thread")
        return view

    @app.get("/api/integrity")
    def integrity() -> dict[str, Any]:
        report = views.integrity()
        if report is None:
            raise HTTPException(404, "integrity report not in this build; run make integrity")
        return report

    @app.get("/api/drivers")
    def drivers() -> list[dict[str, Any]]:
        conn = db.connect(s.working_db)
        try:
            return board_queries.demo_drivers(conn)
        finally:
            conn.close()

    @app.get("/api/board")
    def board(facility_id: str = DEFAULT_FACILITY) -> dict[str, Any]:
        conn = db.connect(s.working_db)
        try:
            return board_queries.board(conn, facility_id, clk.now())
        except KeyError:
            raise HTTPException(404, f"unknown facility {facility_id}") from None
        finally:
            conn.close()

    @app.post("/api/chat")
    def chat(body: ChatIn, request: Request, response: Response) -> dict[str, Any]:
        sid = request.cookies.get(SESSION_COOKIE) or uuid.uuid4().hex
        response.set_cookie(SESSION_COOKIE, sid, httponly=True, samesite="lax")
        used = turns.get(sid, 0)
        if used >= s.max_turns_per_session:
            raise HTTPException(429, "This demo session has used its message allowance.")
        turns[sid] = used + 1
        thread_id = f"WEB-{sid[:8]}-{body.driver_id}"

        from setuhaul.agent import loop  # Track B; imported per call so tests can patch it

        conn = db.connect(s.working_db)
        try:
            with bind(thread_id=thread_id, request_id=body.client_msg_id):
                reply = loop.handle_message(
                    conn,
                    thread_id=thread_id,
                    driver_id=body.driver_id,
                    text=body.text,
                    external_message_id=f"{thread_id}:{body.client_msg_id}",
                    llm=llm(),
                    clock=clk,
                    settings=s,
                    input_mode=body.input_mode,
                    selected_shipment_id=body.shipment_id,
                )
            state = conn.execute(
                "SELECT state FROM thread_state WHERE thread_id = ?", (thread_id,)
            ).fetchone()
            # Display only: what the model picked vs what code decided this turn (UI trace).
            trace = loop.turn_trace(conn, f"{thread_id}:{body.client_msg_id}")
        finally:
            conn.close()
        return {
            "thread_id": thread_id,
            "reply": reply,
            "state": state[0] if state else None,
            "turns_left": s.max_turns_per_session - turns[sid],
            "trace": trace,
        }

    @app.post("/api/reset")
    def reset() -> dict[str, Any]:
        with reset_lock:
            if isinstance(clk, SimulatedClock):
                clk.reset()
            build_working_db()  # system mode: re-shifted to today's date
        log.info("demo reset (data on %s)", data_date())
        return {"ok": True, "now": clk.now().isoformat(), "data_date": data_date()}

    register_analytics(app, s, clk)  # round 3 WP2: /analytics, read-only
    register_timeline(app, s, clk)  # round 3 WP4: /timeline, /whatif, read-only
    register_lab(app, s, clk)  # round 3 WP3: /lab, writes only to a throwaway copy
    register_shipments(app, s, clk)  # round 4 WP6: /shipments; round 5 WP7: plan a shipment (D25)
    register_cases(app, s, clk)  # round 6 WP8: /cases, human review of hand-offs (D26)

    app.mount(
        "/static",
        StaticFiles(directory=str(resources.files("setuhaul.web").joinpath("static"))),
        name="static",
    )
    return app
