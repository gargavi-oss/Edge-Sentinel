"""Turns an unreliable byte stream into packets, and accounts for every loss."""

from __future__ import annotations

from dataclasses import dataclass

from edgesentinel.domain import icd
from edgesentinel.domain.errors import CrcMismatchError
from edgesentinel.domain.packet import FeaturesPacket, is_features_header


class StreamParser:
    """Resynchronising parser. ``feed`` never raises on bad input.

    ``resyncs`` counts losses of framing after the first good packet. Two cases
    are deliberately not resyncs: joining the stream mid-packet when the port
    opens, and a damaged packet whose framing is intact (a CRC error only).
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._locked = False
        self._skipped_bytes = 0
        self._skipped_crc_failures = 0
        self.crc_errors = 0
        self.resyncs = 0
        self.bytes_discarded = 0

    def feed(self, data: bytes) -> list[FeaturesPacket]:
        self._buffer += data
        packets: list[FeaturesPacket] = []
        while (packet := self._next()) is not None:
            packets.append(packet)
        return packets

    def reset_framing(self) -> None:
        """Forget a partial packet, e.g. after the port was reopened."""
        self._buffer.clear()
        self._locked = False
        self._skipped_bytes = self._skipped_crc_failures = 0

    def _next(self) -> FeaturesPacket | None:
        buf = self._buffer
        while True:
            start = buf.find(icd.SOF)
            if start < 0:
                keep = 1 if buf.endswith(icd.SOF[:1]) else 0
                self._discard(len(buf) - keep)
                return None
            self._discard(start)
            if len(buf) < icd.HEADER_BYTES:
                return None
            if not is_features_header(buf):
                self._discard(1)
                continue
            if len(buf) < icd.PACKET_BYTES:
                return None
            try:
                packet = FeaturesPacket.decode(bytes(buf[: icd.PACKET_BYTES]))
            except CrcMismatchError:
                self.crc_errors += 1
                self._skipped_crc_failures += 1
                self._discard(1)
                continue
            del buf[: icd.PACKET_BYTES]
            self._mark_locked()
            return packet

    def _discard(self, count: int) -> None:
        if count:
            del self._buffer[:count]
            self.bytes_discarded += count
            self._skipped_bytes += count

    def _mark_locked(self) -> None:
        framing_lost = self._skipped_bytes != self._skipped_crc_failures * icd.PACKET_BYTES
        if self._locked and framing_lost:
            self.resyncs += 1
        self._locked = True
        self._skipped_bytes = self._skipped_crc_failures = 0


@dataclass(slots=True)
class SequenceTracker:
    """Counts lost SEQ numbers across wrap-around and BTN0 resets."""

    lost: int = 0
    repeated: int = 0
    device_resets: int = 0
    _last: tuple[int, int] | None = None

    def observe(self, packet: FeaturesPacket) -> None:
        previous, self._last = self._last, (packet.seq, packet.ts_ms)
        if previous is None:
            return
        last_seq, last_ts = previous
        if packet.ts_ms < last_ts:  # TS_MS restarts at 0 on reset, so SEQ did too
            self.device_resets += 1
            return
        step = (packet.seq - last_seq) % icd.SEQ_MODULO
        if step == 0:  # IT-0 sends one fixed packet forever
            self.repeated += 1
        else:
            self.lost += step - 1
