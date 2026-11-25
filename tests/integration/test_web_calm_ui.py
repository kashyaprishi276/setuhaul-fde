"""D19 checkpoint 1: the calm UI port of /board, /stage and /chat (round 3 WP1).

Markup and CSS only: the behaviour is covered by test_web_ui.py and test_web_voice.py, and the
DRV006/SHP1006 vs DRV013/SHP1013 race on SLOT-JAI-019 was re-run in headless Chrome
(screenshots in docs/ui/build-screens/round3/wp1/)."""

import re
from dataclasses import replace

import pytest
from starlette.testclient import TestClient

from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

NAV = ["/board", "/stage", "/chat", "/analytics", "/lab", "/whatif"]


@pytest.fixture
def client(tmp_path):
    s = replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")
    app = create_app(s, clock=FixedClock(SNAPSHOT_TS), llm_factory=lambda _s: FakeLLM())
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("page", ["/board", "/stage", "/chat"])
def test_pages_use_calm_css_and_inter(client, page):
    html = client.get(page).text
    assert '<link rel="stylesheet" href="/static/calm.css">' in html
    assert "family=Inter" in html and "IBM+Plex" not in html
    # calm.css comes before ui.css, so the page's own components win where class names meet
    assert html.index("/static/calm.css") < html.index("/static/ui.css")


@pytest.mark.parametrize("page", ["/board", "/stage", "/chat"])
def test_quiet_top_nav_links_every_screen(client, page):
    html = client.get(page).text
    nav = re.search(r'<nav aria-label="Main">(.*?)</nav>', html, re.S)
    assert nav, page
    assert re.findall(r'href="([^"]+)"', nav.group(1)) == NAV
    assert f'<a href="{page}" aria-current="page">' in nav.group(1)


def test_board_shows_kpis_and_keeps_lens_tools_behind_lens_param(client):
    html = client.get("/board").text
    assert 'id="kpis"' in html
    for label in (
        "Arriving in the next 2 hours",
        "Holds waiting for a YES",
        "Free slots left today",
        "Docks down now",
    ):
        assert label in html
    # truck chips, checklist, seam note and inspect line live in one box, hidden unless ?lens=1
    box = re.search(r'<section class="lensbox" id="lensbox" hidden.*?</section>', html, re.S)
    assert box
    for el in ('id="trucks"', 'id="checklist"', 'id="inspect"', 'class="seam-note"'):
        assert el in box.group(0)
    assert "q.get('lens') === '1'" in html


def test_booked_and_held_cells_link_to_the_timeline_on_the_board_only(client):
    js = client.get("/static/js/board.js").text
    assert "/timeline?shipment_id=${encodeURIComponent(s.shipment_id)}" in js
    assert "s.state === 'BOOKED' || s.state === 'HELD'" in js
    assert "link: true" in client.get("/board").text
    assert "link: true" not in client.get("/stage").text  # a stray click must not leave the race


def test_tokens_are_calm_and_keep_the_round2_aliases(client):
    css = client.get("/static/tokens.css").text
    assert "--accent: #3451b2" in css and "--ledger-ink: var(--text)" in css
    login = client.get("/login").text
    assert "--accent: #3451b2" in login and "--ledger-ink" in login


def test_stage_hides_wires_and_scales_its_root_font(client):
    assert "svg.wires{display:none}" in client.get("/static/xray.css").text
    stage = client.get("/stage").text
    assert "html{font-size:clamp(16px,1.25vw,24px)}" in stage
    for step in ('id="s1"', 'id="s2"', 'id="s3"', 'id="s4"', 'id="reset"', 'id="replay"'):
        assert step in stage


def test_phone_option_buttons_are_56px(client):
    css = client.get("/static/ui.css").text
    rule = re.search(r"\.wd-quick button\{([^}]*)\}", css)
    assert rule and "min-height:56px" in rule.group(1)
