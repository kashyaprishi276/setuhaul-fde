"""Run the demo: `python -m setuhaul.web` (port from PORT, default 8000)."""

from __future__ import annotations

import uvicorn

from setuhaul.config import Settings
from setuhaul.log import configure
from setuhaul.web.app import create_app


def main() -> None:
    settings = Settings.from_env()
    configure()
    uvicorn.run(create_app(settings), host="0.0.0.0", port=settings.web_port)  # noqa: S104


if __name__ == "__main__":
    main()
