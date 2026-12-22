"""Helpers shared by the command line tools."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable

from edgesentinel.domain.errors import EdgeSentinelError


def run(main: Callable[[], int]) -> None:
    """Run a tool: expected failures print one line, Ctrl+C exits quietly."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S"
    )
    try:
        sys.exit(main())
    except EdgeSentinelError as error:
        sys.exit(f"error: {error}")
    except KeyboardInterrupt:
        sys.exit(130)
