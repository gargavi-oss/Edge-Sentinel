"""Interfaces the use cases depend on. Infrastructure implements them."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from edgesentinel.domain.icd import Axis
from edgesentinel.domain.models import (
    Alert,
    Assessment,
    FeatureWindow,
    FlagCounts,
    InferenceResult,
    IngestCounters,
    IngestStats,
    Label,
    LabelDraft,
    ModelInfo,
    Session,
    SessionDraft,
    SessionSpan,
    StateTransition,
    TrendPoint,
)
from edgesentinel.domain.packet import FeaturesPacket


class Clock(Protocol):
    def now(self) -> datetime:
        """Current time, timezone-aware UTC."""
        ...


class SourceUnavailable(Exception):
    """The device went away; opening it again may work."""


class SourceExhausted(Exception):
    """A finite source, such as a file, has no more data."""


class ByteSource(Protocol):
    def open(self) -> None: ...

    def read(self) -> bytes:
        """Return available bytes, or ``b""`` after a short timeout."""
        ...

    def close(self) -> None: ...


class SessionRepository(Protocol):
    def add(self, draft: SessionDraft, created_at: datetime) -> Session: ...
    def get(self, session_id: int) -> Session | None: ...
    def list(self) -> list[Session]: ...
    def end(self, session_id: int, ended_at: datetime) -> None: ...


@dataclass(frozen=True, slots=True)
class BucketQuery:
    """A TS_MS range split into equal buckets.

    ``rx_since`` separates device restarts: BTN0 sets TS_MS back to 0, so older
    windows of the same session can carry the same TS_MS values.
    """

    session_id: int
    start_ms: int
    end_ms: int
    bucket_ms: int
    rx_since: datetime | None = None


class WindowRepository(Protocol):
    def add_many(
        self, session_id: int, packets: Sequence[tuple[FeaturesPacket, datetime]]
    ) -> None: ...
    def latest(self, session_id: int | None = None) -> FeatureWindow | None: ...
    def after(self, session_id: int, after_id: int, limit: int) -> list[FeatureWindow]: ...
    def sample(self, session_ids: Sequence[int], limit: int) -> list[FeatureWindow]: ...
    def iterate(self, session_id: int) -> Iterator[FeatureWindow]: ...
    def count_since(self, since: datetime) -> int: ...
    def span(self, session_id: int) -> SessionSpan | None: ...
    def flag_counts(self, session_id: int | None = None) -> dict[int, FlagCounts]: ...
    def trend(self, query: BucketQuery) -> list[TrendPoint]: ...
    def band_history(self, query: BucketQuery) -> list[tuple[int, Mapping[Axis, list[float]]]]: ...


class LabelRepository(Protocol):
    def add(self, draft: LabelDraft, created_at: datetime) -> Label: ...
    def for_session(self, session_id: int) -> list[Label]: ...
    def delete(self, label_id: int) -> bool: ...


class IngestStatsRepository(Protocol):
    def add(self, stats: IngestStats) -> None: ...
    def latest(self) -> IngestStats | None: ...
    def history(self, session_id: int, limit: int) -> list[IngestStats]: ...
    def totals(self, session_id: int | None = None) -> dict[int, IngestCounters]: ...


class InferenceRepository(Protocol):
    def add(self, result: InferenceResult) -> None: ...
    def latest(self, session_id: int) -> InferenceResult | None: ...


class AlertRepository(Protocol):
    def open(self, transition: StateTransition) -> None: ...
    def escalate(self, transition: StateTransition) -> None: ...
    def close_open(self, at: datetime) -> None: ...
    def raise_peak(self, score: float) -> None: ...
    def list(self, limit: int) -> list[Alert]: ...
    def get(self, alert_id: int) -> Alert | None: ...
    def acknowledge(self, alert_id: int, at: datetime, by: str | None) -> None: ...


class AnomalyDetector(Protocol):
    """Strategy for judging windows. S1's model plugs in here."""

    @property
    def info(self) -> ModelInfo: ...

    def assess(self, rig: str, windows: Sequence[FeatureWindow]) -> Assessment | None:
        """Judge a non-empty group of windows; ``None`` if the rig is not commissioned."""
        ...


class DetectorLoader(Protocol):
    def load(self) -> AnomalyDetector | None:
        """Load the model, ``None`` if there is none, or raise ``ModelLoadError``."""
        ...


class TransitionListener(Protocol):
    def on_transition(self, transition: StateTransition) -> None: ...
