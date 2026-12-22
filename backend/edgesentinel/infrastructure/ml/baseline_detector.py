"""Stand-in detector used until S1's model bundle is delivered."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from edgesentinel.application.ports import SessionRepository, WindowRepository
from edgesentinel.domain import icd
from edgesentinel.domain.models import Assessment, FeatureWindow, ModelInfo, SessionKind

FloatArray = NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class _Baseline:
    session_ids: tuple[int, ...]
    mean: FloatArray
    spread: FloatArray
    threshold: float


class BaselineDeviationDetector:
    """Scores how far a machine is from its own commissioning recordings.

    Provisional: it says "this is not how the machine sounded when healthy" and
    cannot name a fault. S1 owns what really counts as an alarm.
    """

    MIN_WINDOWS = 100
    MAX_WINDOWS = 3000
    SPREAD_FLOOR = 0.25  # log2 units; stops very steady bands from dominating
    THRESHOLD_MARGIN = 1.3

    def __init__(self, sessions: SessionRepository, windows: WindowRepository) -> None:
        self._sessions = sessions
        self._windows = windows
        self._baselines: dict[str, _Baseline | None] = {}
        self._sources: dict[str, tuple[int, ...]] = {}

    @property
    def info(self) -> ModelInfo:
        return ModelInfo(
            version="baseline-deviation-v0",
            kind="baseline",
            provisional=True,
            classes=(),
            description=(
                "Compares live windows with this machine's commissioning sessions. "
                "It detects change but cannot name the fault."
            ),
        )

    def assess(self, rig: str, windows: Sequence[FeatureWindow]) -> Assessment | None:
        baseline = self._baseline(rig)
        if baseline is None:
            return None
        scores = self._scores(_features(windows), baseline.mean, baseline.spread)
        return Assessment(float(np.median(scores)), baseline.threshold)

    def _baseline(self, rig: str) -> _Baseline | None:
        """Rebuild only when the rig's set of finished commissioning sessions changes."""
        ids = tuple(
            s.id
            for s in self._sessions.list()
            if s.rig == rig and s.kind is SessionKind.COMMISSION and not s.is_open
        )
        if self._sources.get(rig) != ids:
            self._baselines[rig] = self._build(ids)
            self._sources[rig] = ids
        return self._baselines[rig]

    def _build(self, session_ids: tuple[int, ...]) -> _Baseline | None:
        windows = self._windows.sample(session_ids, self.MAX_WINDOWS)
        if len(windows) < self.MIN_WINDOWS:
            return None
        features = _features(windows)
        mean = features.mean(axis=0)
        spread = np.maximum(features.std(axis=0), self.SPREAD_FLOOR)
        scores = self._scores(features, mean, spread)
        return _Baseline(
            session_ids, mean, spread, float(np.percentile(scores, 99)) * self.THRESHOLD_MARGIN
        )

    @staticmethod
    def _scores(features: FloatArray, mean: FloatArray, spread: FloatArray) -> FloatArray:
        z = (features - mean) / spread
        return np.asarray(np.sqrt((z * z).mean(axis=1)), dtype=np.float64)


def _features(windows: Sequence[FeatureWindow]) -> FloatArray:
    """Per axis: log2 RMS and 31 log2 band energies."""
    rows = []
    for window in windows:
        row: list[float] = []
        for name in icd.AXES:
            axis = window.packet.axis(name)
            row.append(float(np.log2(1 + axis.rms)))
            row.extend(band / icd.LOG2_ENERGY_SCALE for band in axis.bands)
        rows.append(row)
    return np.array(rows, dtype=np.float64)
