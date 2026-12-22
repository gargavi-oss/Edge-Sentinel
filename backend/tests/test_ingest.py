from __future__ import annotations

import threading
from collections import deque

import pytest
from conftest import FakeClock, make_packet

from edgesentinel.application.ingest import IngestOptions, IngestService
from edgesentinel.application.ports import SourceExhausted, SourceUnavailable
from edgesentinel.container import Container
from edgesentinel.domain.errors import ConflictError, NotFoundError
from edgesentinel.domain.models import SessionDraft, SessionKind
from edgesentinel.infrastructure.persistence.repositories import (
    SqliteIngestStatsRepository,
    SqliteSessionRepository,
    SqliteWindowRepository,
)


class ScriptedSource:
    """Yields each item: bytes are returned, exceptions are raised."""

    def __init__(self, *script: bytes | Exception) -> None:
        self._script = deque(script)
        self.opened = 0

    def open(self) -> None:
        self.opened += 1

    def read(self) -> bytes:
        if not self._script:
            raise SourceExhausted
        item = self._script.popleft()
        if isinstance(item, Exception):
            raise item
        return item

    def close(self) -> None: ...


@pytest.fixture
def service(container: Container, clock: FakeClock) -> IngestService:
    db = container.database
    options = IngestOptions(flush_interval_s=0.01, reconnect_interval_s=0.01)
    return IngestService(
        SqliteSessionRepository(db),
        SqliteWindowRepository(db),
        SqliteIngestStatsRepository(db),
        clock,
        options,
    )


def new_session(container: Container, kind: SessionKind = SessionKind.COMMISSION) -> int:
    return container.sessions.create(SessionDraft(kind=kind, rig="rig-a")).id


def test_stores_every_field_unchanged(container: Container, service: IngestService) -> None:
    sid = new_session(container)
    packets = [make_packet(seq, temp_centi=-32768, flags=4) for seq in range(1200)]
    counters = service.run(ScriptedSource(b"".join(p.encode() for p in packets)), sid)
    assert (counters.packets, counters.stored, counters.lost_seq) == (1200, 1200, 0)
    assert [w.packet for w in container.sessions.export(sid)] == packets


def test_survives_an_unplug(container: Container, service: IngestService) -> None:
    sid = new_session(container)
    half = make_packet(2).encode()[:90]
    source = ScriptedSource(
        make_packet(1).encode() + half, SourceUnavailable("unplugged"), make_packet(5).encode()
    )
    counters = service.run(source, sid)
    assert source.opened == 2
    assert (counters.stored, counters.reconnects, counters.lost_seq) == (2, 1, 3)
    assert (counters.crc_errors, counters.resyncs) == (0, 0)


def test_test_packets_only_enter_test_sessions(
    container: Container, service: IngestService
) -> None:
    raw = make_packet(1, flags=8).encode() + make_packet(2).encode()
    refused = service.run(ScriptedSource(raw), new_session(container))
    assert (refused.stored, refused.rejected_test) == (1, 1)
    accepted = service.run(ScriptedSource(raw), new_session(container, SessionKind.TEST))
    assert (accepted.stored, accepted.rejected_test) == (2, 0)


def test_needs_an_open_session(container: Container, service: IngestService) -> None:
    with pytest.raises(NotFoundError):
        service.run(ScriptedSource(), 99)
    sid = new_session(container)
    container.sessions.stop(sid)
    with pytest.raises(ConflictError):
        service.run(ScriptedSource(), sid)


def test_ends_when_the_session_is_stopped(container: Container, service: IngestService) -> None:
    class Silent(ScriptedSource):
        def read(self) -> bytes:
            threading.Event().wait(0.005)
            return b""

    sid = new_session(container)
    threading.Timer(0.1, container.sessions.stop, [sid]).start()
    service.run(Silent(), sid)  # returns; would hang otherwise


def test_totals_add_up_over_runs(container: Container, service: IngestService) -> None:
    sid = new_session(container)
    for _ in range(2):
        service.run(ScriptedSource(make_packet(1).encode() + make_packet(3).encode()), sid)
    quality = container.sessions.overview(sid).quality
    assert (quality.counters.packets, quality.counters.lost_seq) == (4, 2)
    assert quality.must_repeat
