"""Fill a database with simulated recordings, then stream a live demo.

python -m host.demo              # seed (first run only), then stream live
python -m host.demo --seed-only

Every session it creates belongs to the rig "simulated-rig", so nobody mistakes
these numbers for measurements.
"""

from __future__ import annotations

import argparse
import logging
import threading
import uuid
from datetime import UTC, datetime, timedelta

from edgesentinel.config import Settings
from edgesentinel.container import build_container
from edgesentinel.domain import icd
from edgesentinel.domain.models import IngestCounters, IngestStats, SessionDraft, SessionKind
from edgesentinel.infrastructure.persistence.database import Database
from edgesentinel.infrastructure.persistence.repositories import (
    SqliteIngestStatsRepository,
    SqliteSessionRepository,
    SqliteWindowRepository,
)
from edgesentinel.infrastructure.simulation.device import (
    Condition,
    SimulatedFpga,
    SimulatedMachine,
    SimulatedSource,
)
from host import _cli

log = logging.getLogger(__name__)

RIG = "simulated-rig"
SPEEDS_RPM = (1200, 1800, 2400)
# (condition, seconds), repeated for as long as the demo runs.
LIVE_SCRIPT = (
    (Condition.HEALTHY, 60),
    (Condition.IMBALANCE, 40),
    (Condition.HEALTHY, 60),
    (Condition.MISALIGNMENT, 40),
)


def seed(database: Database, seconds: float) -> None:
    plan = [(SessionKind.COMMISSION, Condition.HEALTHY, rpm) for rpm in SPEEDS_RPM]
    plan += [(SessionKind.DATA, condition, 1800) for condition in Condition]
    sessions = SqliteSessionRepository(database)
    windows = SqliteWindowRepository(database)
    stats = SqliteIngestStatsRepository(database)

    count = round(seconds / icd.WINDOW_PERIOD_S)
    period = timedelta(seconds=icd.WINDOW_PERIOD_S)
    start = datetime.now(UTC) - len(plan) * (count * period + timedelta(minutes=2))
    for number, (kind, condition, rpm) in enumerate(plan):
        log.info("simulating %s, %s, %d rpm", kind, condition, rpm)
        session = sessions.add(
            SessionDraft(
                kind=kind,
                rig=RIG,
                label=condition.value,
                speed_rpm=rpm,
                sensor_orientation="Z up",
                operator="simulator",
                notes="Simulated data, not a measurement.",
            ),
            start,
        )
        fpga = SimulatedFpga(SimulatedMachine(rpm, condition, seed=number))
        batch = [(fpga.next_packet(), start + i * period) for i in range(count)]
        windows.add_many(session.id, batch)
        end = start + count * period
        counters = IngestCounters(packets=count, stored=count)
        stats.add(IngestStats(uuid.uuid4().hex, session.id, end, counters))
        sessions.end(session.id, end)
        start = end + timedelta(minutes=2)


def follow_script(machine: SimulatedMachine, stop: threading.Event) -> None:
    while True:
        for condition, seconds in LIVE_SCRIPT:
            log.info("the simulated machine is now: %s", condition)
            machine.condition = condition
            if stop.wait(seconds):
                return


def main() -> int:
    parser = argparse.ArgumentParser(prog="host.demo", description="Simulated demo")
    parser.add_argument("--seed-only", action="store_true")
    parser.add_argument("--seed-seconds", type=float, default=120, help="length of each session")
    args = parser.parse_args()

    settings = Settings()
    container = build_container(settings)
    if not any(o.session.rig == RIG for o in container.sessions.list_overviews()):
        seed(container.database, args.seed_seconds)
    if args.seed_only:
        return 0

    session = container.sessions.create(
        SessionDraft(
            kind=SessionKind.DATA,
            rig=RIG,
            label="healthy",
            speed_rpm=1800,
            operator="simulator",
            notes="Live simulated demo. The condition changes while it runs.",
        )
    )
    machine = SimulatedMachine(1800, seed=99)
    stop = threading.Event()
    threading.Thread(target=follow_script, args=(machine, stop), daemon=True).start()
    log.info("streaming into session %d, Ctrl+C to stop", session.id)
    try:
        container.ingest.run(SimulatedSource(SimulatedFpga(machine)), session.id)
    finally:
        stop.set()
        if container.sessions.get(session.id).is_open:
            container.sessions.stop(session.id)
    return 0


if __name__ == "__main__":
    _cli.run(main)
