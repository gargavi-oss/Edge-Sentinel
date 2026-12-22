"""Ingest use case: byte source to parser to queue to storage.

The reader thread only reads and parses, so slow disk writes can never make the
serial port overflow (handbook 10.3, "Lost SEQ but no CRC errors").
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from edgesentinel.application.ports import (
    ByteSource,
    Clock,
    IngestStatsRepository,
    SessionRepository,
    SourceExhausted,
    SourceUnavailable,
    WindowRepository,
)
from edgesentinel.domain import icd
from edgesentinel.domain.errors import ConflictError, NotFoundError
from edgesentinel.domain.models import IngestCounters, IngestStats, Session
from edgesentinel.domain.packet import FeaturesPacket
from edgesentinel.domain.stream import SequenceTracker, StreamParser

log = logging.getLogger(__name__)

ReceivedPacket = tuple[FeaturesPacket, datetime]


@dataclass(frozen=True, slots=True)
class IngestOptions:
    flush_interval_s: float = 0.2
    stats_interval_s: float = 10.0
    reconnect_interval_s: float = 2.0
    queue_packets: int = 10_000  # about 13 minutes of backlog
    write_batch: int = 500


class PacketReader:
    """Owns the byte source on its own thread and survives an unplug."""

    def __init__(self, source: ByteSource, clock: Clock, options: IngestOptions) -> None:
        self._source = source
        self._clock = clock
        self._options = options
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="packet-reader", daemon=True)
        self.packets: queue.Queue[ReceivedPacket] = queue.Queue(options.queue_packets)
        self.parser = StreamParser()
        self.reconnects = 0
        self.failure: Exception | None = None

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    @property
    def finished(self) -> bool:
        return not self._thread.is_alive()

    def _run(self) -> None:
        opened_before = False
        try:
            while not self._stop.is_set():
                try:
                    self._source.open()
                    if opened_before:
                        self.reconnects += 1
                        self.parser.reset_framing()
                        log.info("port reopened")
                    opened_before = True
                    self._pump()
                except SourceUnavailable as error:
                    log.warning(
                        "source unavailable (%s); retrying in %.0f s",
                        error,
                        self._options.reconnect_interval_s,
                    )
                    self._source.close()
                    self._stop.wait(self._options.reconnect_interval_s)
        except SourceExhausted:
            log.info("end of input")
        except Exception as error:
            log.exception("packet reader stopped")
            self.failure = error
        finally:
            self._source.close()

    def _pump(self) -> None:
        while not self._stop.is_set():
            chunk = self._source.read()
            if not chunk:
                continue
            received_at = self._clock.now()
            for packet in self.parser.feed(chunk):
                self._enqueue((packet, received_at))

    def _enqueue(self, item: ReceivedPacket) -> None:
        while not self._stop.is_set():
            try:
                self.packets.put(item, timeout=0.5)
                return
            except queue.Full:
                log.warning("write queue is full; storage is not keeping up")


class IngestService:
    def __init__(
        self,
        sessions: SessionRepository,
        windows: WindowRepository,
        stats: IngestStatsRepository,
        clock: Clock,
        options: IngestOptions | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._sessions = sessions
        self._windows = windows
        self._stats = stats
        self._clock = clock
        self._options = options or IngestOptions()
        self._monotonic = monotonic

    def run(
        self,
        source: ByteSource,
        session_id: int,
        duration_s: float | None = None,
        stop: threading.Event | None = None,
    ) -> IngestCounters:
        """Record until the source ends, the session is stopped, or time is up."""
        session = self._require_open(session_id)
        run = _IngestRun(session, self._windows, self._options.write_batch)
        reader = PacketReader(source, self._clock, self._options)
        run_id = uuid.uuid4().hex
        stop = stop or threading.Event()
        started = last_stats = self._monotonic()

        reader.start()
        try:
            while not stop.wait(self._options.flush_interval_s):
                finished = reader.finished  # read before draining, or the tail is lost
                run.drain(reader.packets)
                now = self._monotonic()
                if now - last_stats >= self._options.stats_interval_s:
                    self._write_stats(run_id, session.id, run.counters(reader))
                    last_stats = now
                if finished or (duration_s is not None and now - started >= duration_s):
                    break
                if self._is_stopped(session.id):
                    log.info("session %d was stopped", session.id)
                    break
        finally:
            reader.stop()
            run.drain(reader.packets)
            counters = run.counters(reader)
            self._write_stats(run_id, session.id, counters)
        if reader.failure is not None:
            raise reader.failure
        return counters

    def _require_open(self, session_id: int) -> Session:
        session = self._sessions.get(session_id)
        if session is None:
            raise NotFoundError(f"Session {session_id} does not exist. Create it first.")
        if not session.is_open:
            raise ConflictError(f"Session {session_id} has been stopped. Create a new one.")
        return session

    def _is_stopped(self, session_id: int) -> bool:
        session = self._sessions.get(session_id)
        return session is None or not session.is_open

    def _write_stats(self, run_id: str, session_id: int, counters: IngestCounters) -> None:
        self._stats.add(IngestStats(run_id, session_id, self._clock.now(), counters))


class _IngestRun:
    """Applies the ICD acceptance rules and keeps one run's totals."""

    def __init__(self, session: Session, windows: WindowRepository, write_batch: int) -> None:
        self._session = session
        self._windows = windows
        self._write_batch = write_batch
        self._sequence = SequenceTracker()
        self._packets = 0
        self._stored = 0
        self._rejected_test = 0
        self._warned_reserved = False

    def drain(self, packets: queue.Queue[ReceivedPacket]) -> None:
        while True:
            batch: list[ReceivedPacket] = []
            while len(batch) < self._write_batch:
                try:
                    item = packets.get_nowait()
                except queue.Empty:
                    break
                if self._accept(item[0]):
                    batch.append(item)
            if batch:
                self._windows.add_many(self._session.id, batch)
                self._stored += len(batch)
            if packets.empty():
                return

    def counters(self, reader: PacketReader) -> IngestCounters:
        return IngestCounters(
            packets=self._packets,
            stored=self._stored,
            crc_errors=reader.parser.crc_errors,
            resyncs=reader.parser.resyncs,
            lost_seq=self._sequence.lost,
            repeated_seq=self._sequence.repeated,
            device_resets=self._sequence.device_resets,
            rejected_test=self._rejected_test,
            reconnects=reader.reconnects,
        )

    def _accept(self, packet: FeaturesPacket) -> bool:
        self._packets += 1
        self._sequence.observe(packet)
        if packet.flags & icd.FLAGS_RESERVED_MASK and not self._warned_reserved:
            log.warning("reserved flag bits are set: 0x%02x", packet.flags)
            self._warned_reserved = True
        if self._session.kind.accepts(packet):
            return True
        if self._rejected_test == 0:
            log.error(
                "refusing TEST packets: session %d is of kind '%s'. "
                "Set SW0 down, or record into a 'test' session.",
                self._session.id,
                self._session.kind,
            )
        self._rejected_test += 1
        return False
