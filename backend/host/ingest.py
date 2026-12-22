"""Record packets into a session (ICD 3.9).

python -m host.ingest --port COM5 --session-id 3
python -m host.ingest --file capture.bin --session-id 3
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from pathlib import Path

from edgesentinel.application.ports import ByteSource
from edgesentinel.container import build_container
from edgesentinel.domain import icd
from edgesentinel.infrastructure.sources.byte_sources import (
    CapturingSource,
    FileSource,
    SerialSource,
)
from host import _cli


def main() -> int:
    parser = argparse.ArgumentParser(prog="host.ingest", description="Record packets")
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--port", help="serial port, e.g. COM5 or /dev/ttyUSB1")
    source_group.add_argument("--file", type=Path, help="raw capture to read instead of a port")
    parser.add_argument("--session-id", type=int, required=True)
    parser.add_argument("--baud", type=int, default=icd.UART_BAUD)
    parser.add_argument("--seconds", type=float, help="stop after this long")
    parser.add_argument("--capture", type=Path, help="also save the raw bytes to this file")
    args = parser.parse_args()

    source: ByteSource = FileSource(args.file) if args.file else SerialSource(args.port, args.baud)
    if args.capture:
        source = CapturingSource(source, args.capture)

    counters = build_container().ingest.run(source, args.session_id, args.seconds)
    for name, value in asdict(counters).items():
        print(f"{name:>14}: {value}")
    return 0


if __name__ == "__main__":
    _cli.run(main)
