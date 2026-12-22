"""Run the API: ``python -m host.api``.

Always one process: the inference worker lives inside it, and a second one
would raise every alert twice.
"""

from __future__ import annotations

import logging
import sqlite3

import uvicorn

from edgesentinel.api.app import create_app
from edgesentinel.config import Settings
from edgesentinel.container import build_container


def main() -> None:
    settings = Settings()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")
    logging.info("SQLite %s, database %s", sqlite3.sqlite_version, settings.db_path.resolve())
    uvicorn.run(
        create_app(build_container(settings)),
        host=settings.host,
        port=settings.port,
        access_log=False,  # the dashboard polls twice a second
    )


if __name__ == "__main__":
    main()
