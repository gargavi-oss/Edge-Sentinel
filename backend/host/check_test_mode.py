"""IT-1: check that the FPGA in test mode (SW0 up) is bit-exact.

python -m host.check_test_mode --port COM5 --vectors fpga/vectors --seconds 600

The expected features are computed from ``x.hex`` with this package's own
implementation of ICD 3.3, which is first checked against ``bands.hex``.
"""

from __future__ import annotations

import argparse
import time
from dataclasses import fields
from pathlib import Path

import numpy as np

from edgesentinel.domain import icd
from edgesentinel.domain.packet import AxisFeatures, FeaturesPacket
from edgesentinel.domain.stream import SequenceTracker, StreamParser
from edgesentinel.infrastructure.simulation.device import load_test_vector
from edgesentinel.infrastructure.simulation.features import extract
from edgesentinel.infrastructure.sources.byte_sources import SerialSource
from host import _cli

RATE_TOLERANCE_HZ = 0.07


def expected_features(vectors: Path) -> AxisFeatures:
    features = extract(np.stack([load_test_vector(str(vectors / "x.hex"))]))[0]
    golden_bands = tuple(int(w, 16) for w in (vectors / "bands.hex").read_text().split())
    if features.bands != golden_bands:
        raise SystemExit(
            "error: this package's features differ from the golden bands.hex. "
            "Fix that before judging the FPGA."
        )
    return features


def differences(packet: FeaturesPacket, expected: AxisFeatures) -> list[str]:
    found = [] if packet.is_test else ["TEST flag is not set (is SW0 up?)"]
    for name in icd.AXES:
        axis = packet.axis(name)
        for field in fields(AxisFeatures):
            got, want = getattr(axis, field.name), getattr(expected, field.name)
            if got != want:
                found.append(f"{name}.{field.name}: got {got}, expected {want}")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(prog="host.check_test_mode", description="IT-1 checker")
    parser.add_argument("--port", required=True)
    parser.add_argument("--baud", type=int, default=icd.UART_BAUD)
    parser.add_argument("--seconds", type=float, default=600)
    parser.add_argument("--vectors", type=Path, default=Path("fpga/vectors"))
    args = parser.parse_args()

    expected = expected_features(args.vectors)
    stream, sequence = StreamParser(), SequenceTracker()
    arrivals: list[float] = []
    mismatched = 0
    problems: list[str] = []

    source = SerialSource(args.port, args.baud)
    source.open()
    deadline = time.monotonic() + args.seconds
    while (now := time.monotonic()) < deadline:
        for packet in stream.feed(source.read()):
            arrivals.append(now)
            sequence.observe(packet)
            if found := differences(packet, expected):
                mismatched += 1
                problems = problems or found
    source.close()

    span = arrivals[-1] - arrivals[0] if len(arrivals) > 1 else 0
    rate = (len(arrivals) - 1) / span if span else 0.0
    checks = {
        f"{len(arrivals)} packets received": len(arrivals) > 1,
        f"{mismatched} packets with wrong features": mismatched == 0,
        f"{stream.crc_errors} CRC errors": stream.crc_errors == 0,
        f"{sequence.lost} lost SEQ": sequence.lost == 0,
        f"rate {rate:.3f} /s (expected {icd.PACKET_RATE_HZ:.3f} ± {RATE_TOLERANCE_HZ})": abs(
            rate - icd.PACKET_RATE_HZ
        )
        <= RATE_TOLERANCE_HZ,
    }
    for text, ok in checks.items():
        print(f"[{'ok' if ok else '!!'}] {text}")
    for problem in problems:
        print(f"     first mismatch: {problem}")
    passed = all(checks.values())
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    _cli.run(main)
