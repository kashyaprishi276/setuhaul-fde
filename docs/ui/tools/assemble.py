"""Build the self-contained mockups in docs/ui/ from docs/ui/src/. Docs tooling only (stdlib).

    python3 docs/ui/tools/assemble.py

Markers in a src page:
  <!--@tokens-->       final/: <link> to tokens.css;  mockups/: tokens inlined
  <!--@css path-->     inline <style> from docs/ui/src/<path>
  <!--@js path-->      inline <script> from docs/ui/src/<path>;
                       core.js is preceded by SH_MOCK = true
Every output opens from file:// with no server. In production, drop the SH_MOCK line and serve the
same JS as static files (see handoff.md).
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

UI = Path(__file__).resolve().parents[1]
SRC = UI / "src"
MOCK_FLAG = (
    "<script>window.SH_MOCK = true; /* mockup: answers from the in-page mock server */</script>\n"
)


def build(src: Path, dst: Path, tokens: str) -> None:
    html = src.read_text()

    def css(m: re.Match[str]) -> str:
        return "<style>\n" + (SRC / m[1]).read_text() + "</style>"

    def js(m: re.Match[str]) -> str:
        body = (SRC / m[1]).read_text()
        assert "</script" not in body, m[1]
        pre = MOCK_FLAG if m[1] == "core.js" else ""
        return pre + "<script>\n" + body + "</script>"

    if tokens == "link":
        html = html.replace("<!--@tokens-->", '<link rel="stylesheet" href="tokens.css">')
    else:
        inline = "<style>\n" + (SRC / "b/tokens.css").read_text() + "</style>"
        html = html.replace("<!--@tokens-->", inline)
    html = re.sub(r"<!--@css (\S+)-->", css, html)
    html = re.sub(r"<!--@js (\S+)-->", js, html)
    assert "<!--@" not in html, src
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(html)
    print("wrote", dst.relative_to(UI))  # noqa: T201 (CLI docs tool, not src/)


def main() -> None:
    for page in ("board", "chat", "stage", "login"):
        build(SRC / "b" / f"{page}.html", UI / "final" / f"{page}.html", "link")
    shutil.copy(SRC / "b/tokens.css", UI / "final/tokens.css")
    for page in ("board", "chat", "stage", "login"):
        build(SRC / "b" / f"{page}.html", UI / "mockups/direction-b" / f"{page}.html", "inline")
    for d in ("a", "c"):
        for page in ("board", "chat", "stage"):
            p = SRC / d / f"{page}.html"
            if p.exists():
                build(p, UI / f"mockups/direction-{d}" / f"{page}.html", "inline")


if __name__ == "__main__":
    main()
