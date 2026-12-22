"""HTTP contract. Field names carry their unit; conversions follow ICD 3.9."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from edgesentinel.application.monitoring import (
    BandHistory,
    LinkHealth,
    LinkState,
    LiveStatus,
)
from edgesentinel.application.sessions import SessionOverview
from edgesentinel.domain import icd
from edgesentinel.domain.models import (
    Alert,
    DisplayState,
    FeatureWindow,
    FlagCounts,
    IngestCounters,
    IngestStats,
    Label,
    LabelDraft,
    ModelInfo,
    Session,
    SessionDraft,
    SessionKind,
    TrendPoint,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


def to_g(counts: float) -> float:
    return round(counts / icd.COUNTS_PER_G, 5)


def to_celsius(centi: float) -> float | None:
    return None if centi == icd.TEMP_INVALID else round(centi / icd.TEMP_COUNTS_PER_C, 2)


def to_log2(q: float) -> float:
    return round(q / icd.LOG2_ENERGY_SCALE, 3)


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


# --- Meta -------------------------------------------------------------------


class MetaOut(BaseModel):
    icd_version: str
    schema_version: int
    band_edges_hz: list[float]
    packet_rate_hz: float
    link_timeout_s: float
    labels: list[str]


# --- Sessions ---------------------------------------------------------------


class SessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: SessionKind
    rig: Name
    label: Name | None = None
    speed_rpm: int | None = Field(None, ge=0, le=60_000)
    sensor_orientation: ShortText | None = None
    fault_detail: ShortText | None = Field(None, description="Mass or shim used")
    operator: ShortText | None = None
    bitstream_version: ShortText | None = None
    host_commit: ShortText | None = None
    notes: Annotated[str, StringConstraints(max_length=2000)] | None = None

    def to_draft(self) -> SessionDraft:
        return SessionDraft(**self.model_dump())


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: SessionKind
    rig: str
    label: str | None
    speed_rpm: int | None
    sensor_orientation: str | None
    fault_detail: str | None
    operator: str | None
    bitstream_version: str | None
    host_commit: str | None
    notes: str | None
    created_at: datetime
    ended_at: datetime | None

    @classmethod
    def of(cls, session: Session) -> SessionOut:
        return cls.model_validate(session)


class CountersOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    packets: int
    stored: int
    crc_errors: int
    resyncs: int
    lost_seq: int
    repeated_seq: int
    device_resets: int
    rejected_test: int
    reconnects: int

    @classmethod
    def of(cls, counters: IngestCounters) -> CountersOut:
        return cls.model_validate(counters)


class FlagCountsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total: int
    sat: int
    ovr: int
    temp_err: int
    test: int
    excluded: int

    @classmethod
    def of(cls, flags: FlagCounts) -> FlagCountsOut:
        return cls.model_validate(flags)


class QualityOut(BaseModel):
    counters: CountersOut
    flags: FlagCountsOut
    lost_ratio: float
    ovr_ratio: float
    must_repeat: bool = Field(description="Lost SEQ or OVR above 0.1 % (handbook 9.2)")


class SessionOverviewOut(BaseModel):
    session: SessionOut
    duration_s: float
    first_ts_ms: int | None
    last_ts_ms: int | None
    quality: QualityOut

    @classmethod
    def of(cls, overview: SessionOverview) -> SessionOverviewOut:
        span, quality = overview.span, overview.quality
        return cls(
            session=SessionOut.of(overview.session),
            # Windows counted, not clock difference: correct for replayed files too.
            duration_s=round(quality.flags.total * icd.WINDOW_PERIOD_S, 1),
            first_ts_ms=span.first_ts_ms if span else None,
            last_ts_ms=span.last_ts_ms if span else None,
            quality=QualityOut(
                counters=CountersOut.of(quality.counters),
                flags=FlagCountsOut.of(quality.flags),
                lost_ratio=quality.lost_ratio,
                ovr_ratio=quality.ovr_ratio,
                must_repeat=quality.must_repeat,
            ),
        )


class RecordCommandOut(BaseModel):
    port: str
    description: str
    likely: bool = Field(description="Probably the UART of the FPGA board")
    command: str


class RecordCommandsOut(BaseModel):
    """Ready to paste into a terminal on the computer that runs the API."""

    detected: list[RecordCommandOut]
    template: str = Field(description="For a port that was not detected: replace PORT")


class LabelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session: int = Field(description="Session id")
    t_start_ms: int = Field(ge=0)
    t_end_ms: int = Field(gt=0)
    label: Name
    author: ShortText | None = None

    def to_draft(self) -> LabelDraft:
        return LabelDraft(self.session, self.t_start_ms, self.t_end_ms, self.label, self.author)


class LabelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    t_start_ms: int
    t_end_ms: int
    label: str
    author: str | None
    created_at: datetime

    @classmethod
    def of(cls, label: Label) -> LabelOut:
        return cls.model_validate(label)


# --- Live data --------------------------------------------------------------


class AxisOut(BaseModel):
    mean_g: float
    peak_g: float
    rms_g: float


class AxesOut(BaseModel):
    x: AxisOut
    y: AxisOut
    z: AxisOut


class WindowOut(BaseModel):
    session_id: int
    seq: int
    ts_ms: int
    rx_time: datetime
    temp_c: float | None
    flags: int
    axes: AxesOut

    @classmethod
    def of(cls, window: FeatureWindow) -> WindowOut:
        packet = window.packet
        axes = {
            name: AxisOut(
                mean_g=to_g(packet.axis(name).mean),
                peak_g=to_g(packet.axis(name).peak),
                rms_g=to_g(packet.axis(name).rms),
            )
            for name in icd.AXES
        }
        return cls(
            session_id=window.session_id,
            seq=packet.seq,
            ts_ms=packet.ts_ms,
            rx_time=window.rx_time,
            temp_c=to_celsius(packet.temp_centi),
            flags=packet.flags,
            axes=AxesOut(**axes),
        )


class InferenceOut(BaseModel):
    at: datetime
    score: float | None
    threshold: float | None
    label: str | None
    confidence: float | None
    model_version: str
    windows_used: int
    windows_skipped: dict[str, int]


class LatestOut(BaseModel):
    state: DisplayState
    session: SessionOut | None
    window: WindowOut | None
    inference: InferenceOut | None

    @classmethod
    def of(cls, live: LiveStatus) -> LatestOut:
        inference = None
        if live.inference is not None:
            result, a = live.inference, live.inference.assessment
            inference = InferenceOut(
                at=result.at,
                score=a.score if a else None,
                threshold=a.threshold if a else None,
                label=a.label if a else None,
                confidence=a.confidence if a else None,
                model_version=result.model_version,
                windows_used=result.windows_used,
                windows_skipped=dict(result.windows_skipped),
            )
        return cls(
            state=live.state,
            session=SessionOut.of(live.session) if live.session else None,
            window=WindowOut.of(live.window) if live.window else None,
            inference=inference,
        )


class TrendPointOut(BaseModel):
    ts_ms: int
    rms_g: tuple[float, float, float] = Field(description="Mean RMS of the bucket: X, Y, Z")
    peak_g: tuple[float, float, float] = Field(description="Highest peak: X, Y, Z")
    temp_c: float | None
    windows: int
    excluded: int = Field(description="Windows flagged SAT, OVR or TEST")

    @classmethod
    def of(cls, point: TrendPoint) -> TrendPointOut:
        rx, ry, rz = (to_g(v) for v in point.rms)
        px, py, pz = (to_g(v) for v in point.peak)
        return cls(
            ts_ms=point.ts_ms,
            rms_g=(rx, ry, rz),
            peak_g=(px, py, pz),
            temp_c=None if point.temp_centi is None else to_celsius(point.temp_centi),
            windows=point.windows,
            excluded=point.excluded,
        )


class TrendOut(BaseModel):
    session_id: int
    bucket_ms: int
    points: list[TrendPointOut]


class BandsOut(BaseModel):
    """log2 band energy (q / 1024), one value per band."""

    x: list[float]
    y: list[float]
    z: list[float]


class SpectrumOut(BaseModel):
    session_id: int
    ts_ms: int
    log2_energy: BandsOut

    @classmethod
    def of(cls, window: FeatureWindow) -> SpectrumOut:
        bands = {a: [to_log2(q) for q in window.packet.axis(a).bands] for a in icd.AXES}
        return cls(
            session_id=window.session_id,
            ts_ms=window.packet.ts_ms,
            log2_energy=BandsOut(**bands),
        )


class BandColumnsOut(BaseModel):
    """One list of 31 bands for each time in ``times_ms``."""

    x: list[list[float]]
    y: list[list[float]]
    z: list[list[float]]


class SpectrumHistoryOut(BaseModel):
    session_id: int
    bucket_ms: int
    times_ms: list[int]
    log2_energy: BandColumnsOut

    @classmethod
    def of(cls, history: BandHistory) -> SpectrumHistoryOut:
        columns = {
            axis: [[to_log2(q) for q in column] for column in history.bands[axis]]
            for axis in icd.AXES
        }
        return cls(
            session_id=history.session_id,
            bucket_ms=history.bucket_ms,
            times_ms=history.times_ms,
            log2_energy=BandColumnsOut(**columns),
        )


# --- Device -----------------------------------------------------------------


class LinkOut(BaseModel):
    state: LinkState
    packet_rate_hz: float = Field(description="Average over the last 10 s")
    expected_rate_hz: float
    seconds_since_last_packet: float | None


class HealthOut(BaseModel):
    status: Literal["ok"] = "ok"
    link: LinkOut
    session: SessionOut | None
    device_uptime_ms: int | None
    counters: CountersOut | None = Field(description="Latest ingest run, written every 10 s")
    counters_at: datetime | None
    flags: FlagCountsOut
    machine_state: DisplayState
    inference_running: bool
    inference_error: str | None = Field(description="Set while the model keeps failing")

    @classmethod
    def of(cls, health: LinkHealth, inference_running: bool) -> HealthOut:
        since = health.seconds_since_last_packet
        return cls(
            link=LinkOut(
                state=health.state,
                packet_rate_hz=round(health.packet_rate_hz, 2),
                expected_rate_hz=round(icd.PACKET_RATE_HZ, 3),
                seconds_since_last_packet=None if since is None else round(since, 1),
            ),
            session=SessionOut.of(health.session) if health.session else None,
            device_uptime_ms=health.device_uptime_ms,
            counters=CountersOut.of(health.ingest.counters) if health.ingest else None,
            counters_at=health.ingest.at if health.ingest else None,
            flags=FlagCountsOut.of(health.flags),
            machine_state=health.machine_state,
            inference_running=inference_running,
            inference_error=health.inference_error,
        )


class IngestStatsOut(BaseModel):
    run_id: str
    session_id: int
    at: datetime
    counters: CountersOut

    @classmethod
    def of(cls, stats: IngestStats) -> IngestStatsOut:
        return cls(
            run_id=stats.run_id,
            session_id=stats.session_id,
            at=stats.at,
            counters=CountersOut.of(stats.counters),
        )


# --- Alerts and model -------------------------------------------------------


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    rig: str
    severity: Literal["watch", "alarm"]
    opened_at: datetime
    closed_at: datetime | None
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    label: str | None
    peak_score: float
    threshold: float

    @classmethod
    def of(cls, alert: Alert) -> AlertOut:
        return cls.model_validate(alert)


class AcknowledgeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    by: ShortText | None = None


class ModelOut(BaseModel):
    version: str
    kind: Literal["bundle", "baseline"]
    provisional: bool
    classes: list[str]
    description: str
    load_error: str | None

    @classmethod
    def of(cls, info: ModelInfo, load_error: str | None) -> ModelOut:
        return cls.model_validate(
            {
                "version": info.version,
                "kind": info.kind,
                "provisional": info.provisional,
                "classes": list(info.classes),
                "description": info.description,
                "load_error": load_error,
            }
        )


class Metrics(BaseModel):
    """``metrics.json``, written by S1's evaluation. Unknown keys pass through."""

    model_config = ConfigDict(extra="allow", protected_namespaces=())

    model_version: str | None = None
    split: str | None = Field(None, description="e.g. leave-one-session-out")
    accuracy: float | None = None
    macro_f1: float | None = None
    false_alarm_rate: float | None = None
    classes: list[str] = []
    per_class_recall: dict[str, float] = {}
    confusion_matrix: list[list[int]] = Field([], description="Rows: true, columns: predicted")


class MetricsOut(BaseModel):
    available: bool
    metrics: Metrics | None
