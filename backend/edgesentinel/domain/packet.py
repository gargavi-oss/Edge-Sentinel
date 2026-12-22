"""FEATURES packet v1 (ICD 3.4): a pure value object with its wire codec."""

from __future__ import annotations

import binascii
import struct
from dataclasses import dataclass

from edgesentinel.domain import icd
from edgesentinel.domain.errors import CrcMismatchError, PacketError
from edgesentinel.domain.icd import Flags

_HEADER = struct.Struct("<2sBBHIH")
_PAYLOAD_HEAD = struct.Struct("<hB")
_AXIS = struct.Struct(f"<hHH{icd.NUM_BANDS}H")
_CRC = struct.Struct("<H")

assert _HEADER.size == icd.HEADER_BYTES
assert _PAYLOAD_HEAD.size + 3 * _AXIS.size == icd.PAYLOAD_BYTES


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE. ``crc16(b"123456789") == 0x29B1``."""
    return binascii.crc_hqx(data, 0xFFFF)


@dataclass(frozen=True, slots=True)
class AxisFeatures:
    """Raw integers for one axis, exactly as the FPGA sent them."""

    mean: int
    peak: int
    rms: int
    bands: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class FeaturesPacket:
    seq: int
    ts_ms: int
    temp_centi: int
    flags: int
    x: AxisFeatures
    y: AxisFeatures
    z: AxisFeatures

    @property
    def is_test(self) -> bool:
        return bool(self.flags & Flags.TEST)

    def axis(self, name: icd.Axis) -> AxisFeatures:
        return {"x": self.x, "y": self.y, "z": self.z}[name]

    def encode(self) -> bytes:
        body = _HEADER.pack(
            icd.SOF,
            icd.PACKET_VERSION,
            icd.TYPE_FEATURES,
            self.seq,
            self.ts_ms,
            icd.PAYLOAD_BYTES,
        ) + _PAYLOAD_HEAD.pack(self.temp_centi, self.flags)
        for axis in (self.x, self.y, self.z):
            body += _AXIS.pack(axis.mean, axis.peak, axis.rms, *axis.bands)
        return body + _CRC.pack(crc16(body))

    @classmethod
    def decode(cls, raw: bytes) -> FeaturesPacket:
        if len(raw) != icd.PACKET_BYTES:
            raise PacketError(f"expected {icd.PACKET_BYTES} bytes, got {len(raw)}")
        if not is_features_header(raw):
            raise PacketError("header is not a v1 FEATURES packet")
        (expected,) = _CRC.unpack_from(raw, icd.PACKET_BYTES - _CRC.size)
        if crc16(raw[: -_CRC.size]) != expected:
            raise CrcMismatchError("CRC mismatch")

        _, _, _, seq, ts_ms, _ = _HEADER.unpack_from(raw)
        temp, flags = _PAYLOAD_HEAD.unpack_from(raw, icd.HEADER_BYTES)
        offset = icd.HEADER_BYTES + _PAYLOAD_HEAD.size
        axes = []
        for i in range(3):
            mean, peak, rms, *bands = _AXIS.unpack_from(raw, offset + i * _AXIS.size)
            axes.append(AxisFeatures(mean, peak, rms, tuple(bands)))
        return cls(seq, ts_ms, temp, flags, *axes)


def is_features_header(raw: bytes | bytearray) -> bool:
    sof, version, kind, _, _, length = _HEADER.unpack_from(raw)
    return bool(
        sof == icd.SOF
        and version == icd.PACKET_VERSION
        and kind == icd.TYPE_FEATURES
        and length == icd.PAYLOAD_BYTES
    )
