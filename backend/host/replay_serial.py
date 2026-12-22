"""Stand in for the FPGA on a serial port, at the real packet rate.

python -m host.replay_serial --port COM20 --condition imbalance
python -m host.replay_serial --port COM20 --file capture.bin
python -m host.replay_serial --port COM20 --test-vector fpga/vectors/x.hex
"""

from __future__ import annotations

import argparse
import itertools
import logging
from collections.abc import Iterator
from pathlib import Path

import serial

from edgesentinel.domain import icd
from edgesentinel.domain.stream import StreamParser
from edgesentinel.infrastructure.simulation.device import (
    Condition,
    LinkNoise,
    Pacer,
    SimulatedFpga,
    SimulatedMachine,
    load_test_vector,
)
from host import _cli

log = logging.getLogger(__name__)


def simulated(args: argparse.Namespace) -> Iterator[bytes]:
    machine = SimulatedMachine(args.rpm, Condition(args.condition), seed=args.machine)
    vector = load_test_vector(args.test_vector) if args.test_vector else None
    fpga = SimulatedFpga(machine, test_vector=vector)
    while True:
        yield fpga.next_packet().encode()


def recorded(path: Path) -> Iterator[bytes]:
    for packet in StreamParser().feed(path.read_bytes()):
        yield packet.encode()


def main() -> int:
    parser = argparse.ArgumentParser(prog="host.replay_serial", description="Simulated FPGA")
    parser.add_argument("--port", required=True)
    parser.add_argument("--baud", type=int, default=icd.UART_BAUD)
    parser.add_argument("--file", type=Path, help="recorded .bin file instead of simulation")
    parser.add_argument("--test-vector", help="x.hex: behave as if SW0 were up")
    parser.add_argument("--machine", type=int, default=0, help="random seed of the machine")
    parser.add_argument("--condition", choices=[c.value for c in Condition], default="healthy")
    parser.add_argument("--rpm", type=float, default=1800)
    parser.add_argument("--corrupt", type=float, default=0, help="share of packets damaged, 0 to 1")
    parser.add_argument("--count", type=int, help="stop after this many packets")
    args = parser.parse_args()

    packets = recorded(args.file) if args.file else simulated(args)
    noise, pacer = LinkNoise(args.corrupt), Pacer()
    sent = 0
    with serial.Serial(args.port, args.baud) as port:
        log.info("sending to %s, Ctrl+C to stop", args.port)
        for raw in itertools.islice(packets, args.count):
            pacer.wait()
            port.write(noise.apply(raw))
            sent += 1
    log.info("sent %d packets", sent)
    return 0


if __name__ == "__main__":
    _cli.run(main)
