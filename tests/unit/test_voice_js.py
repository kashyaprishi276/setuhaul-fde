"""Runs the voice.js unit tests (tests/js/*.test.mjs, Node's built-in runner) inside `make test`
(decision D18). Skips, never fails, when `node` isn't installed."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VOICE_JS = ROOT / "src" / "setuhaul" / "web" / "static" / "js" / "voice.js"
NODE = shutil.which("node")

needs_node = pytest.mark.skipif(NODE is None, reason="node is not on PATH")


@needs_node
def test_voice_js_parses():
    r = subprocess.run([NODE, "--check", str(VOICE_JS)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


@needs_node
def test_voice_js_unit_tests_pass():
    # Explicit files, not the directory: Node 22's `--test <dir>` does not expand a directory.
    files = sorted(str(p) for p in (ROOT / "tests" / "js").glob("*.test.mjs"))
    assert files, "no JS tests found in tests/js/"
    r = subprocess.run(
        [NODE, "--test", *files], capture_output=True, text=True, cwd=ROOT, timeout=120
    )
    assert r.returncode == 0, r.stdout + r.stderr
