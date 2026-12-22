import math

import numpy as np
import pytest

from edgesentinel.domain import icd
from edgesentinel.infrastructure.simulation.device import (
    Condition,
    SimulatedFpga,
    SimulatedMachine,
)
from edgesentinel.infrastructure.simulation.features import _fft, extract, quantise_log2


def test_silence_gives_zero_features() -> None:
    [axis] = extract(np.zeros((1, 4096), dtype=np.int64))
    assert (axis.mean, axis.peak, axis.rms, set(axis.bands)) == (0, 0, 0, {0})


def test_fixed_point_fft_follows_the_exact_transform() -> None:
    x = np.random.default_rng(1).integers(-8000, 8000, 4096)
    re, im = _fft(x)
    exact = np.fft.fft(x) / 4096 * 64
    # Rounding half up adds about +0.25 LSB per stage (12 stages): ICD 3.3 step 8, by design.
    assert np.abs(re + 1j * im - exact).max() < 6


def test_tone_on_bin_100() -> None:
    n = np.arange(4096)
    tone = np.round(8000 * np.sin(2 * np.pi * 100 * n / 4096) - 500).astype(np.int64)
    [axis] = extract(tone[None])
    assert abs(axis.mean + 500) <= 1
    assert axis.rms == pytest.approx(8000 / math.sqrt(2), abs=1)
    assert int(np.argmax(axis.bands)) == 10  # bins 96 to 127


@pytest.mark.parametrize("power", [0, 1, 4095, 4096, 123_456_789, 2**50])
def test_log_quantiser(power: int) -> None:
    assert quantise_log2(power) == pytest.approx(1024 * math.log2(1 + power / 4096), abs=1.5)


@pytest.mark.parametrize("rpm", [1200, 1800, 2400])
def test_simulated_imbalance_shows_at_shaft_frequency(rpm: int) -> None:
    """The same expectation as IT-3."""
    fpga = SimulatedFpga(SimulatedMachine(rpm, Condition.IMBALANCE))
    packet = fpga.next_packet()
    band = next(b for b in range(31) if icd.BAND_EDGES_HZ[b + 1] > rpm / 60)
    assert int(np.argmax(packet.x.bands)) == band
    assert packet.z.mean == pytest.approx(icd.COUNTS_PER_G, rel=0.08)
    assert (packet.seq, packet.ts_ms) == (0, 154)
