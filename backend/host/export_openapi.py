"""Write the API description that the frontend generates its types from.

python -m host.export_openapi ../frontend/openapi.json
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from edgesentinel.api.app import create_app
from edgesentinel.config import Settings
from edgesentinel.container import build_container


def main() -> None:
    target = Path(sys.argv[1])
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(db_path=Path(folder) / "empty.db", frontend_dist=Path(folder))
        description = create_app(build_container(settings), run_worker=False).openapi()
    target.write_text(json.dumps(description, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
