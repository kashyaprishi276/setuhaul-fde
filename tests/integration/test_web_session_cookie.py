"""The demo session cookie (sh_sid) is set when a page loads, not only on the first chat.

Found by the round 3 WP1 headless-Chrome run: on a fresh browser, two first chats (DRV006 and
DRV013) sent in parallel with no cookie yet each mint their own session and only one cookie
survives, so one driver's thread (WEB-<sid>-DRV006) is orphaned. Round 4 shows the race in two
Driver tabs side by side; setting the cookie on page load gives both tabs one session.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from starlette.testclient import TestClient

from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ToolChoice
from setuhaul.web.app import SESSION_COOKIE, create_app


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def make_client(settings, llm=None):
    app = create_app(
        settings, clock=FixedClock(SNAPSHOT_TS), llm_factory=lambda s: llm or FakeLLM()
    )
    return TestClient(app)


@pytest.mark.parametrize("path", ["/driver", "/docks"])
def test_page_load_sets_the_session_cookie(settings, path):
    with make_client(settings) as c:
        r = c.get(path)
        assert r.status_code == 200
        assert c.cookies.get(SESSION_COOKIE)


def test_page_load_keeps_an_existing_session(settings):
    with make_client(settings) as c:
        c.get("/driver")
        sid = c.cookies.get(SESSION_COOKIE)
        r = c.get("/docks")
        assert SESSION_COOKIE not in r.headers.get("set-cookie", "")
        assert c.cookies.get(SESSION_COOKIE) == sid


def test_first_chat_after_page_load_uses_the_page_session(settings):
    # DRV006 / SHP1006 in a Driver tab. Its thread must belong to the page's session.
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="11:20", intent="REPORT_DELAY")],
        choices=[ToolChoice(action="identify_shipment"), ToolChoice(action="search_options")],
    )
    with make_client(settings, llm) as c:
        c.get("/driver?driver=DRV006")
        sid = c.cookies.get(SESSION_COOKIE)
        r = c.post(
            "/api/chat",
            json={"driver_id": "DRV006", "text": "Reaching 11:20", "client_msg_id": "m-cookie-1"},
        )
        assert r.status_code == 200, r.text
        assert c.cookies.get(SESSION_COOKIE) == sid
