"""Integer feature pipeline written from ICD 3.3 (feature definition v1.1).

This is an independent implementation for the simulator and the test-mode check.
``golden/features.py`` stays the reference: tests/test_golden_vectors.py compares
the two on ``fpga/vectors`` whenever those files are present.
"""

from __future__ import annotations

from math import isqrt

import numpy as np
from numpy.typing import NDArray

from edgesentinel.domain import icd
from edgesentinel.domain.packet import AxisFeatures

IntArray = NDArray[np.int64]

_N = icd.WINDOW_SAMPLES
_BITS = 12
_ROUND = 1 << 14


def _q15(values: NDArray[np.float64]) -> IntArray:
    scaled = np.round(values * 32768).astype(np.int64)
    return np.clip(scaled, -32768, 32767)


_HANN = _q15(0.5 * (1 - np.cos(2 * np.pi * np.arange(_N) / _N)))
_TW_COS = _q15(np.cos(-2 * np.pi * np.arange(_N // 2) / _N))
_TW_SIN = _q15(np.sin(-2 * np.pi * np.arange(_N // 2) / _N))
_LOG_LUT = np.round(1024 * np.log2(1 + np.arange(4096) / 4096)).astype(np.int64)
_BIT_REVERSED = np.array([int(f"{i:0{_BITS}b}"[::-1], 2) for i in range(_N)])


def _fft(samples: IntArray) -> tuple[IntArray, IntArray]:
    """Radix-2 fixed-point FFT with rounding halving at each stage (steps 7, 8)."""
    re = (samples[..., _BIT_REVERSED] << 6).copy()
    im = np.zeros_like(re)
    shape = re.shape
    for stage in range(1, _BITS + 1):
        m, h = 1 << stage, 1 << (stage - 1)
        c, s = _TW_COS[:: _N // m], _TW_SIN[:: _N // m]
        re, im = re.reshape(*shape[:-1], -1, m), im.reshape(*shape[:-1], -1, m)
        u_re, u_im = re[..., :h].copy(), im[..., :h].copy()
        v_re, v_im = re[..., h:], im[..., h:]
        t_re = (v_re * c - v_im * s + _ROUND) >> 15
        t_im = (v_re * s + v_im * c + _ROUND) >> 15
        re[..., :h], im[..., :h] = (u_re + t_re + 1) >> 1, (u_im + t_im + 1) >> 1
        re[..., h:], im[..., h:] = (u_re - t_re + 1) >> 1, (u_im - t_im + 1) >> 1
        re, im = re.reshape(shape), im.reshape(shape)
    return re, im


def quantise_log2(power: int) -> int:
    """Step 11: 1024 * log2(1 + power / 4096), integers only."""
    v = power + 4096
    e = v.bit_length() - 1
    mantissa = (v >> (e - 12)) & 0xFFF
    return min(max(1024 * e + int(_LOG_LUT[mantissa]) - 12288, 0), 65535)


def extract(samples: IntArray) -> list[AxisFeatures]:
    """Features for each row of an (axes, 4096) array of raw signed samples."""
    x = samples.astype(np.int64)
    mean = np.clip(x.sum(axis=-1) >> 12, -32768, 32767)
    xd = x - mean[..., None]
    peak = np.minimum(np.abs(xd).max(axis=-1), 65535)
    sum_squares = (xd * xd).sum(axis=-1)
    windowed = (xd * _HANN + _ROUND) >> 15
    re, im = _fft(windowed)
    used = icd.BAND_EDGES_BINS[-1]
    power = re[..., :used] ** 2 + im[..., :used] ** 2
    band_power = np.add.reduceat(power, icd.BAND_EDGES_BINS[:-1], axis=-1)
    return [
        AxisFeatures(
            mean=int(mean[i]),
            peak=int(peak[i]),
            rms=min((isqrt(int(sum_squares[i]) >> 10) + 1) >> 1, 65535),
            bands=tuple(quantise_log2(int(p)) for p in band_power[i]),
        )
        for i in range(x.shape[0])
    ]
