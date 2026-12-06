"""Round 4 (D24): one portal shell for every page, the Driver app with its floating assistant, Docks
and Shipments, and Stage removed. Markup and static-file checks only; behaviour is covered by
test_web_ui.py, test_web_voice.py and test_web_shipments.py, and the DRV006/SHP1006 vs
DRV013/SHP1013 race and the DRV015/SHP1015 hand-off were re-run in headless Chrome (screenshots in
docs/ui/build-screens/round4/)."""

import re
from dataclasses import replace
from importlib import resources

import pytest
from starlette.testclient import TestClient

from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

APPS = ["/driver", "/docks", "/shipments", "/cases", "/analytics", "/timeline", "/whatif", "/lab"]
PAGES = {
    "/driver": "driver",
    "/docks": "docks",
    "/shipments": "shipments",
    "/cases": "cases",
    "/analytics": "analytics",
    "/timeline": "timeline",
    "/whatif": "whatif",
    "/lab": "lab",
    "/how-it-works": "docs",
}
STATIC = resources.files("setuhaul.web").joinpath("static")


@pytest.fixture
def client(tmp_path):
    s = replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")
    app = create_app(s, clock=FixedClock(SNAPSHOT_TS), llm_factory=lambda _s: FakeLLM())
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize(("path", "app"), PAGES.items())
def test_every_page_uses_the_one_shell(client, path, app):
    html = client.get(path).text
    assert html.startswith("<!DOCTYPE html>")
    assert '<link rel="stylesheet" href="/static/portal.css">' in html
    assert '<script src="/static/js/shell.js"></script>' in html
    assert f'<body data-app="{app}">' in html and 'id="main"' in html
    assert "family=Inter" in html
    for old in ("calm.css", "tokens.css", "ui.css", "xray.css", "/stage"):
        assert old not in html, (path, old)
    # the shell script comes before the page's own scripts, so they can use SH.Shell
    scripts = re.findall(r'<script src="([^"]+)"', html)
    assert scripts[0] == "/static/js/shell.js"


def test_shell_lists_only_the_apps_that_exist(client):
    js = client.get("/static/js/shell.js").text
    hrefs = re.findall(r"href: '([^']+)'", js)
    assert hrefs == APPS
    assert "/stage" not in js and "LOCKED" not in js
    for label in ("SERVICES", "RESOURCES", "System status", "/how-it-works", "/healthz"):
        assert label in js
    assert "Operations Portal" in js


@pytest.mark.parametrize(
    "path", ["/static/stage.html", "/static/calm.css", "/static/tokens.css", "/static/ui.css"]
)
def test_old_files_are_gone(client, path):
    assert client.get(path).status_code == 404


def test_no_hard_coded_snapshot_date_in_static():
    # WP5 moves the data to today's date: every date on screen comes from the API.
    hits = []
    for f in STATIC.rglob("*"):
        if f.is_file() and f.suffix in {".html", ".js", ".css"}:
            text = f.read_text(encoding="utf-8")
            for bad in ("4 Aug", "4 August", "2026-08-04", "snapshot 10:15", "10:15 snapshot"):
                if bad in text:
                    hits.append(f"{f.name}: {bad}")
    assert hits == []


def test_driver_app_has_trip_appointment_journey_slots_and_assistant(client):
    html = client.get("/driver").text
    for el in (
        'id="kpis"',
        'id="trip"',
        'id="appt"',
        'id="steps"',
        'id="slots"',
        'id="drv"',
        'id="aw"',
        'id="fab"',
        'id="human"',
        'id="phone"',
    ):
        assert el in html, el
    assert "Dispatch assistant" in html and "Talk to a person" in html
    for src in ("voice.js", "phone.js", "driver.js", "lens.js", "trace.js"):
        assert f'<script src="/static/js/{src}"></script>' in html
    # read-only stepper: no button on the page changes the journey
    assert "Read-only" in client.get("/static/js/driver.js").text


def test_driver_js_reads_only_and_books_only_through_the_chat(client):
    js = client.get("/static/js/driver.js").text
    for api in ("/api/shipments?driver_id=", "/api/feasibility?shipment_id=", "/api/drivers"):
        assert api in js
    assert "method: 'POST'" not in js and "/api/reset" not in js
    # "Talk to a person" goes through the normal chat path, so code's escalation decides
    assert "phone.send('I want to talk to a person.'" in js
    # slot cards only pre-fill the composer; nothing is sent until the driver presses Send
    assert "never sent" in js


def test_driver_suggestions_are_relative_to_the_clock_and_name_the_city(client):
    js = client.get("/static/js/driver.js").text
    assert "SH.clock.now()" in js and "65 * 60e3" in js and "s.facility.city" in js
    # no fixed time of day in any suggested text
    assert not re.search(r"(Reaching|reaching|ETA)[^`'\"]{0,20}\b\d{1,2}:\d{2}\b", js)


def test_phone_option_buttons_stay_56px(client):
    css = client.get("/static/portal.css").text
    rule = re.search(r"\.wd-quick button\{([^}]*)\}", css)
    assert rule and "min-height:56px" in rule.group(1)


def test_docks_keeps_kpis_needs_attention_reset_and_lens_behind_param(client):
    html = client.get("/docks").text
    for label in (
        "Arriving in the next 2 hours",
        "Holds waiting for a YES",
        "Free slots left today",
        "Docks down now",
        "Needs attention",
        'id="reset"',
        'id="board"',
    ):
        assert label in html
    box = re.search(r'<section class="card" id="lensbox" hidden.*?</section>', html, re.S)
    assert box
    for el in ('id="trucks"', 'id="checklist"', 'id="inspect"'):
        assert el in box.group(0)
    assert "q.get('lens') === '1'" in html
    assert "link: true" in html


def test_docks_switches_facility_from_the_url(client):
    html = client.get("/docks").text
    assert 'id="facs"' in html  # Jaipur | Gurugram switcher, filled from /api/board facilities
    assert "q.get('facility')" in html
    assert "'/api/board?facility_id=' + encodeURIComponent(FAC)" in html
    assert "b.facilities" in html


def test_booked_and_held_cells_link_to_the_timeline(client):
    js = client.get("/static/js/board.js").text
    assert "/timeline?shipment_id=${encodeURIComponent(s.shipment_id)}" in js
    assert "s.state === 'BOOKED' || s.state === 'HELD'" in js


def test_shipments_page_is_a_read_only_table(client):
    html = client.get("/shipments").text
    js = client.get("/static/js/shipments.js").text
    for col in ("Shipment", "Destination", "ETA", "Status", "Driver", "Vehicle", "Appointment"):
        assert f">{col}</th>" in html
    assert 'data-scope="active"' in html and 'data-scope="all"' in html
    assert "/api/shipments?scope=" in js and "/timeline?shipment_id=" in js
    assert "Plan new shipment" in html  # round 5 (D25): the one write on this page
    for absent in ("Cancel", "Slot change"):
        assert absent not in html  # no buttons that don't work yet


def test_how_it_works_names_the_database_and_reads_the_date_from_healthz(client):
    html = client.get("/how-it-works").text
    assert "SQLite" in html and "setuhaul_schema_and_seed.sql" in html
    assert "fetch('/healthz'" in html and "data_date" in html
