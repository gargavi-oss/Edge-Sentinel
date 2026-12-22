"""Simulated machine and FPGA. For plumbing tests and demos, never for results."""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray

from edgesentinel.domain import icd
from edgesentinel.domain.icd import Flags
from edgesentinel.domain.packet import FeaturesPacket
from edgesentinel.infrastructure.simulation.features import IntArray, extract


class Condition(StrEnum):
    HEALTHY = "healthy"
    IMBALANCE = "imbalance"
    MISALIGNMENT = "misalignment"
    LOOSENESS = "looseness"


@dataclass(frozen=True, slots=True)
class _Signature:
    """Shaft-harmonic amplitudes in counts, per axis, and the noise level."""

    harmonics: dict[int, tuple[float, float, float]]
    noise: float = 40.0
    impacts: float = 0.0


_SIGNATURES: dict[Condition, _Signature] = {
    Condition.HEALTHY: _Signature({1: (70, 60, 25), 2: (18, 15, 8)}),
    Condition.IMBALANCE: _Signature({1: (720, 640, 70), 2: (30, 26, 10)}),
    Condition.MISALIGNMENT: _Signature({1: (150, 120, 160), 2: (420, 360, 520), 3: (90, 70, 110)}),
    Condition.LOOSENESS: _Signature(
        {1: (260, 220, 240), 2: (190, 170, 180), 3: (150, 130, 140), 4: (110, 90, 100)},
        noise=70.0,
        impacts=900.0,
    ),
}


class SimulatedMachine:
    """Continuous three-axis vibration in raw sensor counts, Z carrying gravity."""

    def __init__(
        self, speed_rpm: float = 1800, condition: Condition = Condition.HEALTHY, seed: int = 0
    ) -> None:
        self.speed_rpm = speed_rpm
        self.condition = condition
        self._rng = np.random.default_rng(seed)
        self._phase = 0.0
        self._drift = 0.0

    def next_samples(self, count: int) -> IntArray:
        signature = _SIGNATURES[self.condition]
        step = 2 * np.pi * (self.speed_rpm / 60) / icd.SAMPLE_RATE_HZ
        phase = self._phase + step * np.arange(1, count + 1)
        self._phase = float(phase[-1] % (2 * np.pi))
        self._drift = 0.97 * self._drift + float(self._rng.normal(0, 0.015))

        signal: NDArray[np.float64] = self._rng.normal(0, signature.noise, (3, count))
        for order, amplitudes in signature.harmonics.items():
            for axis, amplitude in enumerate(amplitudes):
                signal[axis] += amplitude * (1 + self._drift) * np.sin(order * phase + axis)
        # Structural resonance: broadband energy around 1.4 kHz, excited by the running shaft.
        carrier = np.sin(2 * np.pi * 1400 * np.arange(count) / icd.SAMPLE_RATE_HZ)
        signal += 25 * carrier * (1 + 0.5 * np.sin(phase))
        if signature.impacts:
            since_impact = (phase % (2 * np.pi)) / step / icd.SAMPLE_RATE_HZ
            ring = np.exp(-since_impact * 900) * np.sin(2 * np.pi * 2600 * since_impact)
            signal += signature.impacts * ring * np.array([[1.0], [0.9], [1.1]])
        signal[2] += icd.COUNTS_PER_G
        return np.clip(np.round(signal), -32768, 32767).astype(np.int64)


class SimulatedFpga:
    """Produces FEATURES packets with the FPGA's window overlap, SEQ and TS_MS."""

    def __init__(
        self, machine: SimulatedMachine, temp_c: float = 27.0, test_vector: IntArray | None = None
    ) -> None:
        self.machine = machine
        self._temp_c = temp_c
        self._windows = 0
        self._test_features = None if test_vector is None else extract(np.stack([test_vector] * 3))
        self._history = machine.next_samples(icd.HOP_SAMPLES)

    def next_packet(self) -> FeaturesPacket:
        flags = Flags.NONE
        if self._test_features is not None:
            features, flags = self._test_features, Flags.TEST
        else:
            newest = self.machine.next_samples(icd.HOP_SAMPLES)
            window = np.concatenate([self._history, newest], axis=1)
            self._history = newest
            features = extract(window)
            if np.any((window == -32768) | (window == 32767)):
                flags |= Flags.SAT
        warmth = 6 * (1 - np.exp(-self._windows / 6000))
        packet = FeaturesPacket(
            seq=self._windows % icd.SEQ_MODULO,
            ts_ms=round((self._windows + 2) * icd.WINDOW_PERIOD_S * 1000),
            temp_centi=round((self._temp_c + warmth) * 8) * 25 >> 1,
            flags=int(flags),
            x=features[0],
            y=features[1],
            z=features[2],
        )
        self._windows += 1
        return packet


class LinkNoise:
    """Flips one random bit in a given share of packets."""

    def __init__(self, probability: float, seed: int = 0) -> None:
        self._probability = probability
        self._rng = np.random.default_rng(seed)

    def apply(self, raw: bytes) -> bytes:
        if self._rng.random() >= self._probability:
            return raw
        damaged = bytearray(raw)
        damaged[int(self._rng.integers(len(damaged)))] ^= 1 << int(self._rng.integers(8))
        return bytes(damaged)


class Pacer:
    """Holds a fixed rate without accumulating drift."""

    def __init__(self, period_s: float = icd.WINDOW_PERIOD_S) -> None:
        self._period_s = period_s
        self._due = time.monotonic()

    def wait(self) -> None:
        self._due += self._period_s
        delay = self._due - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        elif delay < -1:
            self._due = time.monotonic()  # fell behind, e.g. the laptop slept


class SimulatedSource:
    """A ``ByteSource`` that behaves like the FPGA on a serial port, in real time."""

    def __init__(self, fpga: SimulatedFpga, noise: LinkNoise | None = None) -> None:
        self._fpga = fpga
        self._noise = noise or LinkNoise(0)
        self._pacer = Pacer()

    def open(self) -> None:
        self._pacer = Pacer()

    def read(self) -> bytes:
        self._pacer.wait()
        return self._noise.apply(self._fpga.next_packet().encode())

    def close(self) -> None:
        pass


def load_test_vector(path: str) -> IntArray:
    """Read ``x.hex``: 4096 lines, each a 16-bit two's complement word in hex."""
    with open(path, encoding="ascii") as file:
        words = np.array([int(word, 16) for word in file.read().split()], dtype=np.int64)
    if words.shape != (icd.WINDOW_SAMPLES,) or bool(np.any(words > 0xFFFF)):
        raise ValueError(f"{path}: expected {icd.WINDOW_SAMPLES} 16-bit hex words")
    return np.where(words >= 0x8000, words - 0x10000, words)
