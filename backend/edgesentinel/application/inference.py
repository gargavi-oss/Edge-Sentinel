"""Live inference: runs once a second, independent of API traffic."""

from __future__ import annotations

import logging
import threading
from collections import Counter
from collections.abc import Sequence
from datetime import timedelta

from edgesentinel.application.ports import (
    AlertRepository,
    AnomalyDetector,
    Clock,
    DetectorLoader,
    InferenceRepository,
    SessionRepository,
    TransitionListener,
    WindowRepository,
)
from edgesentinel.domain import icd
from edgesentinel.domain.errors import ModelLoadError
from edgesentinel.domain.hysteresis import HysteresisMachine, HysteresisPolicy
from edgesentinel.domain.models import (
    FeatureWindow,
    InferenceResult,
    MachineState,
    Session,
    SessionKind,
    StateTransition,
    excluded_reasons,
)

log = logging.getLogger(__name__)

MAX_WINDOWS_PER_TICK = 64


class ModelRegistry:
    """Holds the active detector and swaps it atomically on reload."""

    def __init__(self, loader: DetectorLoader, fallback: AnomalyDetector) -> None:
        self._loader = loader
        self._fallback = fallback
        self._active = fallback
        self.load_error: str | None = None

    @property
    def active(self) -> AnomalyDetector:
        return self._active

    def reload(self) -> AnomalyDetector:
        """Load the bundle. On failure the current detector stays in service."""
        try:
            loaded = self._loader.load()
        except ModelLoadError as error:
            self.load_error = str(error)
            raise
        self.load_error = None
        self._active = loaded or self._fallback
        log.info("active model: %s", self._active.info.version)
        return self._active


class InferenceMonitor:
    """Tells the dashboard whether verdicts are being produced at all."""

    FAILURES_BEFORE_ERROR = 3  # one bad tick must not blank the state

    def __init__(self) -> None:
        self._failures = 0
        self._last_error: str | None = None

    @property
    def error(self) -> str | None:
        return self._last_error if self._failures >= self.FAILURES_BEFORE_ERROR else None

    def succeeded(self) -> None:
        self._failures = 0

    def failed(self, error: Exception) -> None:
        self._failures += 1
        self._last_error = f"{type(error).__name__}: {error}"


class AlertRecorder:
    """Keeps one alert per excursion: opened, maybe escalated, then closed."""

    def __init__(self, alerts: AlertRepository) -> None:
        self._alerts = alerts

    def on_transition(self, transition: StateTransition) -> None:
        if transition.current is MachineState.NORMAL:
            self._alerts.close_open(transition.at)
        elif transition.previous is MachineState.NORMAL:
            self._alerts.open(transition)
        else:
            self._alerts.escalate(transition)


class InferenceService:
    """Evaluates the live session. Call ``tick`` periodically from one thread."""

    def __init__(
        self,
        sessions: SessionRepository,
        windows: WindowRepository,
        results: InferenceRepository,
        alerts: AlertRepository,
        models: ModelRegistry,
        clock: Clock,
        listeners: Sequence[TransitionListener] = (),
        policy: HysteresisPolicy | None = None,
    ) -> None:
        self._sessions = sessions
        self._windows = windows
        self._results = results
        self._alerts = alerts
        self._models = models
        self._clock = clock
        self._listeners = listeners
        self._machine = HysteresisMachine(policy)
        self._session_id: int | None = None
        self._cursor = 0

    def tick(self) -> InferenceResult | None:
        latest = self._windows.latest()
        if latest is None:
            return None
        if self._clock.now() - latest.rx_time > timedelta(seconds=icd.LINK_TIMEOUT_S):
            return None  # nothing live to judge
        session = self._sessions.get(latest.session_id)
        if session is None:
            return None
        if session.id != self._session_id:
            self._begin(session, latest)
        if session.kind is not SessionKind.DATA:
            return None  # test vectors, or a machine declared healthy to set its baseline

        fresh = self._windows.after(session.id, self._cursor, MAX_WINDOWS_PER_TICK)
        if not fresh:
            return None
        self._cursor = fresh[-1].id
        result = self._evaluate(session, fresh)
        self._results.add(result)
        return result

    def _begin(self, session: Session, latest: FeatureWindow) -> None:
        """Start clean on a new session, looking only at the last second of it."""
        self._session_id = session.id
        self._cursor = max(0, latest.id - round(icd.PACKET_RATE_HZ))
        self._machine.reset()
        self._alerts.close_open(self._clock.now())

    def _evaluate(self, session: Session, windows: list[FeatureWindow]) -> InferenceResult:
        usable: list[FeatureWindow] = []
        skipped: Counter[str] = Counter()
        for window in windows:
            reasons = excluded_reasons(window.packet.flags)
            if reasons:
                skipped.update(reasons)
            else:
                usable.append(window)

        now = self._clock.now()
        detector = self._models.active
        assessment = detector.assess(session.rig, usable) if usable else None
        state: MachineState | None = None
        if assessment is not None:
            previous = self._machine.state
            state = self._machine.update(assessment.is_anomalous)
            if state is not previous:
                transition = StateTransition(
                    now, session.id, session.rig, previous, state, assessment
                )
                for listener in self._listeners:
                    listener.on_transition(transition)
            elif state is not MachineState.NORMAL:
                self._alerts.raise_peak(assessment.score)
        elif not usable:
            state = self._machine.state  # flagged data is no evidence either way
        return InferenceResult(
            at=now,
            session_id=session.id,
            state=state,
            assessment=assessment,
            model_version=detector.info.version,
            windows_used=len(usable),
            windows_skipped=dict(skipped),
        )


class InferenceWorker:
    """Background thread. One failed tick is logged and never ends the loop."""

    def __init__(
        self, service: InferenceService, monitor: InferenceMonitor, interval_s: float = 1.0
    ) -> None:
        self._service = service
        self._monitor = monitor
        self._interval_s = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="inference", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def run_once(self) -> None:
        try:
            self._service.tick()
        except Exception as error:
            log.exception("inference tick failed")
            self._monitor.failed(error)
        else:
            self._monitor.succeeded()

    def _run(self) -> None:
        while not self._stop.wait(self._interval_s):
            self.run_once()
