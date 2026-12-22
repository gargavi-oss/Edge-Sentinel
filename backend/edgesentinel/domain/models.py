"""Entities and value objects shared by every layer. No I/O, no frameworks."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from datetime import datetime
from enum import StrEnum

from edgesentinel.domain import icd
from edgesentinel.domain.packet import FeaturesPacket

# Keep in step with golden/config.py CLASSES (handbook 7.3).
FAULT_CLASSES: tuple[str, ...] = ("healthy", "imbalance", "misalignment", "looseness")


class SessionKind(StrEnum):
    COMMISSION = "commission"
    DATA = "data"
    TEST = "test"

    def accepts(self, packet: FeaturesPacket) -> bool:
        """ICD 3.5: TEST packets belong only in sessions of kind 'test'."""
        return not packet.is_test or self is SessionKind.TEST


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionDraft:
    kind: SessionKind
    rig: str
    label: str | None = None
    speed_rpm: int | None = None
    sensor_orientation: str | None = None
    fault_detail: str | None = None  # mass or shim used
    operator: str | None = None
    bitstream_version: str | None = None
    host_commit: str | None = None
    notes: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Session(SessionDraft):
    id: int
    created_at: datetime
    ended_at: datetime | None = None

    @property
    def is_open(self) -> bool:
        return self.ended_at is None


@dataclass(frozen=True, slots=True)
class FeatureWindow:
    """One stored packet, with the host clock time at which it arrived."""

    id: int
    session_id: int
    rx_time: datetime
    packet: FeaturesPacket


@dataclass(frozen=True, slots=True)
class LabelDraft:
    session_id: int
    t_start_ms: int
    t_end_ms: int
    label: str
    author: str | None = None


@dataclass(frozen=True, slots=True)
class Label:
    id: int
    session_id: int
    t_start_ms: int
    t_end_ms: int
    label: str
    author: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class IngestCounters:
    """Cumulative totals for one ingest run."""

    packets: int = 0
    stored: int = 0
    crc_errors: int = 0
    resyncs: int = 0
    lost_seq: int = 0
    repeated_seq: int = 0
    device_resets: int = 0
    rejected_test: int = 0
    reconnects: int = 0

    def __add__(self, other: IngestCounters) -> IngestCounters:
        return IngestCounters(
            **{f.name: getattr(self, f.name) + getattr(other, f.name) for f in fields(self)}
        )


@dataclass(frozen=True, slots=True)
class IngestStats:
    run_id: str
    session_id: int
    at: datetime
    counters: IngestCounters


@dataclass(frozen=True, slots=True)
class FlagCounts:
    total: int = 0
    sat: int = 0
    ovr: int = 0
    temp_err: int = 0
    test: int = 0
    excluded: int = 0  # windows with SAT, OVR or TEST


@dataclass(frozen=True, slots=True)
class SessionSpan:
    first_ts_ms: int
    last_ts_ms: int
    first_rx: datetime
    last_rx: datetime


@dataclass(frozen=True, slots=True)
class TrendPoint:
    """Averages over one time bucket, still in raw units."""

    ts_ms: int
    rms: tuple[float, float, float]
    peak: tuple[int, int, int]
    temp_centi: float | None
    windows: int
    excluded: int


class MachineState(StrEnum):
    NORMAL = "normal"
    WATCH = "watch"
    ALARM = "alarm"


class DisplayState(StrEnum):
    """What the dashboard shows: machine state plus the reasons not to have one."""

    NORMAL = "normal"
    WATCH = "watch"
    ALARM = "alarm"
    COMMISSIONING = "commissioning"
    NOT_COMMISSIONED = "not_commissioned"
    MODEL_ERROR = "model_error"
    LINK_LOST = "link_lost"
    TEST_MODE = "test_mode"
    STARTING = "starting"


@dataclass(frozen=True, slots=True)
class Assessment:
    """A detector's verdict on a group of windows from one machine."""

    score: float
    threshold: float
    label: str | None = None
    confidence: float | None = None

    @property
    def is_anomalous(self) -> bool:
        return self.score > self.threshold


@dataclass(frozen=True, slots=True)
class InferenceResult:
    at: datetime
    session_id: int
    state: MachineState | None  # None: machine not commissioned
    assessment: Assessment | None
    model_version: str
    windows_used: int
    windows_skipped: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class StateTransition:
    at: datetime
    session_id: int
    rig: str
    previous: MachineState
    current: MachineState
    assessment: Assessment


@dataclass(frozen=True, slots=True)
class Alert:
    id: int
    session_id: int
    rig: str
    severity: MachineState
    opened_at: datetime
    closed_at: datetime | None
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    label: str | None
    peak_score: float
    threshold: float


@dataclass(frozen=True, slots=True)
class ModelInfo:
    version: str
    kind: str  # "bundle" or "baseline"
    provisional: bool
    classes: tuple[str, ...]
    description: str


def rig_key(name: str) -> str:
    """Names that differ only in case, spaces, hyphens or underscores are one machine."""
    return "-".join(name.casefold().replace("_", " ").replace("-", " ").split())


def excluded_reasons(flags: int) -> list[str]:
    """Why a window must not reach a model; empty when it may."""
    return [
        flag.name
        for flag in icd.Flags
        if flag & icd.FLAGS_EXCLUDED_FROM_INFERENCE and flags & flag and flag.name
    ]
