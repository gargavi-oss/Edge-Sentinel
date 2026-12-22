"""Read side of the dashboard: link health, live state, trends and spectra."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from edgesentinel.application.inference import InferenceMonitor
from edgesentinel.application.ports import (
    AlertRepository,
    BucketQuery,
    Clock,
    InferenceRepository,
    IngestStatsRepository,
    SessionRepository,
    WindowRepository,
)
from edgesentinel.domain import icd
from edgesentinel.domain.errors import ConflictError, NotFoundError
from edgesentinel.domain.icd import Axis
from edgesentinel.domain.models import (
    Alert,
    DisplayState,
    FeatureWindow,
    FlagCounts,
    InferenceResult,
    IngestStats,
    Session,
    SessionKind,
    TrendPoint,
)

RATE_WINDOW_S = 10
RX_SLACK = timedelta(seconds=1)
RESULT_MAX_AGE = timedelta(seconds=10)


class LinkState(StrEnum):
    CONNECTED = "connected"
    LOST = "lost"
    NO_DATA = "no_data"  # nothing has ever been recorded


@dataclass(frozen=True, slots=True)
class LinkHealth:
    state: LinkState
    packet_rate_hz: float
    seconds_since_last_packet: float | None
    device_uptime_ms: int | None
    session: Session | None
    ingest: IngestStats | None
    flags: FlagCounts
    machine_state: DisplayState
    inference_error: str | None


@dataclass(frozen=True, slots=True)
class LiveStatus:
    state: DisplayState
    session: Session | None
    window: FeatureWindow | None
    inference: InferenceResult | None


@dataclass(frozen=True, slots=True)
class BandHistory:
    session_id: int
    bucket_ms: int
    times_ms: list[int]
    bands: Mapping[Axis, list[list[float]]]


class MonitoringService:
    def __init__(
        self,
        sessions: SessionRepository,
        windows: WindowRepository,
        stats: IngestStatsRepository,
        results: InferenceRepository,
        inference: InferenceMonitor,
        clock: Clock,
    ) -> None:
        self._sessions = sessions
        self._windows = windows
        self._stats = stats
        self._results = results
        self._inference = inference
        self._clock = clock

    def health(self) -> LinkHealth:
        latest = self._windows.latest()
        ingest = self._stats.latest()
        if latest is None:
            return LinkHealth(
                state=LinkState.NO_DATA,
                packet_rate_hz=0.0,
                seconds_since_last_packet=None,
                device_uptime_ms=None,
                session=None,
                ingest=ingest,
                flags=FlagCounts(),
                machine_state=DisplayState.LINK_LOST,
                inference_error=self._inference.error,
            )
        now = self._clock.now()
        rate = self._windows.count_since(now - timedelta(seconds=RATE_WINDOW_S)) / RATE_WINDOW_S
        return LinkHealth(
            state=self._link_state(latest),
            packet_rate_hz=rate,
            seconds_since_last_packet=max(0.0, (now - latest.rx_time).total_seconds()),
            device_uptime_ms=latest.packet.ts_ms,
            session=self._sessions.get(latest.session_id),
            ingest=ingest,
            flags=self._windows.flag_counts(latest.session_id).get(latest.session_id, FlagCounts()),
            machine_state=self.live().state,
            inference_error=self._inference.error,
        )

    def live(self) -> LiveStatus:
        window = self._windows.latest()
        if window is None:
            return LiveStatus(DisplayState.LINK_LOST, None, None, None)
        session = self._sessions.get(window.session_id)
        result = self._results.latest(window.session_id)
        if result is not None and self._clock.now() - result.at > RESULT_MAX_AGE:
            result = None  # an old verdict must not look current
        return LiveStatus(self._display_state(window, session, result), session, window, result)

    def latest_window(self) -> FeatureWindow:
        window = self._windows.latest()
        if window is None:
            raise NotFoundError("No packets have been recorded yet.")
        return window

    def trend(
        self, session_id: int | None, seconds: float | None, points: int
    ) -> tuple[int, int, list[TrendPoint]]:
        """Return (session id, bucket length in ms, points)."""
        query = self._query(session_id, seconds, points)
        return query.session_id, query.bucket_ms, self._windows.trend(query)

    def band_history(
        self, session_id: int | None, seconds: float | None, columns: int
    ) -> BandHistory:
        query = self._query(session_id, seconds, columns)
        rows = self._windows.band_history(query)
        return BandHistory(
            query.session_id,
            query.bucket_ms,
            [t for t, _ in rows],
            {axis: [bands[axis] for _, bands in rows] for axis in icd.AXES},
        )

    def ingest_history(self, session_id: int | None, limit: int) -> list[IngestStats]:
        if session_id is None:
            latest = self._stats.latest()
            if latest is None:
                return []
            session_id = latest.session_id
        return self._stats.history(session_id, limit)

    def _query(self, session_id: int | None, seconds: float | None, buckets: int) -> BucketQuery:
        if session_id is None:
            session_id = self.latest_window().session_id
        elif self._sessions.get(session_id) is None:
            raise NotFoundError(f"Session {session_id} does not exist.")

        if seconds is None:
            span = self._windows.span(session_id)
            start, end = (span.first_ts_ms, span.last_ts_ms) if span else (0, 0)
            return BucketQuery(session_id, start, end, _bucket_ms(start, end, buckets))

        latest = self._windows.latest(session_id)
        if latest is None:
            return BucketQuery(session_id, 0, 0, 1)
        end = latest.packet.ts_ms
        start = max(0, end - round(seconds * 1000))
        rx_since = latest.rx_time - timedelta(milliseconds=end - start) - RX_SLACK
        return BucketQuery(session_id, start, end, _bucket_ms(start, end, buckets), rx_since)

    def _link_state(self, latest: FeatureWindow) -> LinkState:
        age = self._clock.now() - latest.rx_time
        timeout = timedelta(seconds=icd.LINK_TIMEOUT_S)
        return LinkState.LOST if age > timeout else LinkState.CONNECTED

    def _display_state(
        self, window: FeatureWindow, session: Session | None, result: InferenceResult | None
    ) -> DisplayState:
        if self._link_state(window) is not LinkState.CONNECTED:
            return DisplayState.LINK_LOST
        if window.packet.is_test or (session and session.kind is SessionKind.TEST):
            return DisplayState.TEST_MODE
        if session and session.kind is SessionKind.COMMISSION:
            return DisplayState.COMMISSIONING
        if self._inference.error is not None:
            return DisplayState.MODEL_ERROR  # before any verdict that is still on record
        if result is None:
            return DisplayState.STARTING
        if result.state is None:
            return DisplayState.NOT_COMMISSIONED
        return DisplayState(result.state.value)


class AlertService:
    def __init__(self, alerts: AlertRepository, clock: Clock) -> None:
        self._alerts = alerts
        self._clock = clock

    def list(self, limit: int) -> list[Alert]:
        return self._alerts.list(limit)

    def acknowledge(self, alert_id: int, by: str | None) -> Alert:
        alert = self._alerts.get(alert_id)
        if alert is None:
            raise NotFoundError(f"Alert {alert_id} does not exist.")
        if alert.acknowledged_at is not None:
            raise ConflictError(f"Alert {alert_id} has already been acknowledged.")
        self._alerts.acknowledge(alert_id, self._clock.now(), by)
        updated = self._alerts.get(alert_id)
        assert updated is not None
        return updated


def _bucket_ms(start_ms: int, end_ms: int, buckets: int) -> int:
    window_ms = math.ceil(icd.WINDOW_PERIOD_S * 1000)
    return max(window_ms, math.ceil((end_ms - start_ms + 1) / buckets))
