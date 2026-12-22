from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from edgesentinel.api.app import create_app
from edgesentinel.config import Settings
from edgesentinel.container import Container, build_container
from edgesentinel.domain import icd
from edgesentinel.domain.models import SessionDraft, SessionKind
from edgesentinel.domain.packet import AxisFeatures, FeaturesPacket
from edgesentinel.infrastructure.persistence.repositories import SqliteWindowRepository


class FakeClock:
    def __init__(self) -> None:
        self.time = datetime(2027, 1, 8, 12, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.time

    def advance(self, seconds: float) -> None:
        self.time += timedelta(seconds=seconds)


def make_packet(seq: int = 1, level: int = 4000, **changes: int) -> FeaturesPacket:
    axis = AxisFeatures(-12, 900, 300, tuple(level + b for b in range(icd.NUM_BANDS)))
    values = {"ts_ms": seq * 77, "temp_centi": 2450, "flags": 0, **changes}
    return FeaturesPacket(seq=seq, x=axis, y=axis, z=axis, **values)


class Recorder:
    """Writes windows as if they arrived in real time on the fake clock."""

    def __init__(self, container: Container, clock: FakeClock) -> None:
        self._windows = SqliteWindowRepository(container.database)
        self._container = container
        self._clock = clock
        self._seq = 0

    def session(self, kind: SessionKind, rig: str = "rig-a") -> int:
        label = "healthy" if kind is SessionKind.DATA else None
        return self._container.sessions.create(SessionDraft(kind=kind, rig=rig, label=label)).id

    def second(self, session_id: int, level: int = 4000, flags: int = 0) -> None:
        for _ in range(13):
            self._clock.advance(1 / 13)
            self._seq += 1
            jitter = self._seq * 37 % 101
            packet = make_packet(self._seq, level + jitter, flags=flags)
            self._windows.add_many(session_id, [(packet, self._clock.now())])

    def commission(self, rig: str = "rig-a") -> None:
        sid = self.session(SessionKind.COMMISSION, rig)
        for _ in range(12):
            self.second(sid)
        self._container.sessions.stop(sid)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def container(tmp_path: Path, clock: FakeClock) -> Container:
    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "test.db",
        model_path=tmp_path / "model.joblib",
        metrics_path=tmp_path / "metrics.json",
        frontend_dist=tmp_path / "dist",
    )
    return build_container(settings, clock)


@pytest.fixture
def recorder(container: Container, clock: FakeClock) -> Recorder:
    return Recorder(container, clock)


@pytest.fixture
def client(container: Container) -> Iterator[TestClient]:
    with TestClient(create_app(container, run_worker=False)) as test_client:
        yield test_client
