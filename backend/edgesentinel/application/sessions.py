"""Recording sessions, labels and per-session data quality."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace

from edgesentinel.application.ports import (
    Clock,
    IngestStatsRepository,
    LabelRepository,
    SessionRepository,
    WindowRepository,
)
from edgesentinel.domain.errors import ConflictError, NotFoundError, RuleViolationError
from edgesentinel.domain.models import (
    FAULT_CLASSES,
    FeatureWindow,
    FlagCounts,
    IngestCounters,
    Label,
    LabelDraft,
    Session,
    SessionDraft,
    SessionKind,
    SessionSpan,
    rig_key,
)

# Handbook 9.2: above this, the session is repeated next time.
MAX_LOSS_RATIO = 0.001


@dataclass(frozen=True, slots=True)
class DataQuality:
    counters: IngestCounters
    flags: FlagCounts

    @property
    def lost_ratio(self) -> float:
        expected = self.counters.packets + self.counters.lost_seq
        return self.counters.lost_seq / expected if expected else 0.0

    @property
    def ovr_ratio(self) -> float:
        return self.flags.ovr / self.flags.total if self.flags.total else 0.0

    @property
    def must_repeat(self) -> bool:
        return max(self.lost_ratio, self.ovr_ratio) > MAX_LOSS_RATIO


@dataclass(frozen=True, slots=True)
class SessionOverview:
    session: Session
    span: SessionSpan | None
    quality: DataQuality


class SessionService:
    def __init__(
        self,
        sessions: SessionRepository,
        windows: WindowRepository,
        labels: LabelRepository,
        stats: IngestStatsRepository,
        clock: Clock,
    ) -> None:
        self._sessions = sessions
        self._windows = windows
        self._labels = labels
        self._stats = stats
        self._clock = clock

    def create(self, draft: SessionDraft) -> Session:
        if draft.label is not None and draft.label not in FAULT_CLASSES:
            raise RuleViolationError(f"Label must be one of: {', '.join(FAULT_CLASSES)}.")
        if draft.kind is SessionKind.DATA and draft.label is None:
            raise RuleViolationError("A data session needs a label.")
        if draft.kind is SessionKind.COMMISSION:
            if draft.label not in (None, "healthy"):
                raise RuleViolationError("A commissioning session records a healthy machine.")
            draft = replace(draft, label="healthy")
        draft = replace(draft, rig=self._known_spelling(draft.rig))
        return self._sessions.add(draft, self._clock.now())

    def get(self, session_id: int) -> Session:
        session = self._sessions.get(session_id)
        if session is None:
            raise NotFoundError(f"Session {session_id} does not exist.")
        return session

    def stop(self, session_id: int) -> Session:
        if not self.get(session_id).is_open:
            raise ConflictError(f"Session {session_id} has already been stopped.")
        self._sessions.end(session_id, self._clock.now())
        return self.get(session_id)

    def overview(self, session_id: int) -> SessionOverview:
        session = self.get(session_id)
        return self._overview(
            session, self._windows.flag_counts(session_id), self._stats.totals(session_id)
        )

    def list_overviews(self) -> list[SessionOverview]:
        flags, totals = self._windows.flag_counts(), self._stats.totals()
        return [self._overview(s, flags, totals) for s in self._sessions.list()]

    def export(self, session_id: int) -> Iterator[FeatureWindow]:
        self.get(session_id)
        return self._windows.iterate(session_id)

    def add_label(self, draft: LabelDraft) -> Label:
        self.get(draft.session_id)
        if draft.label not in FAULT_CLASSES:
            raise RuleViolationError(f"Label must be one of: {', '.join(FAULT_CLASSES)}.")
        if draft.t_end_ms <= draft.t_start_ms:
            raise RuleViolationError("The label must end after it starts.")
        span = self._windows.span(draft.session_id)
        if span is None or draft.t_start_ms > span.last_ts_ms or draft.t_end_ms < span.first_ts_ms:
            raise RuleViolationError("The label's time range holds no recorded data.")
        for other in self._labels.for_session(draft.session_id):
            if draft.t_start_ms < other.t_end_ms and other.t_start_ms < draft.t_end_ms:
                raise ConflictError(
                    f"This range overlaps '{other.label}' from {other.t_start_ms / 1000:.1f} s "
                    f"to {other.t_end_ms / 1000:.1f} s. Choose a range outside it, "
                    "or delete that label first."
                )
        return self._labels.add(draft, self._clock.now())

    def labels(self, session_id: int) -> list[Label]:
        self.get(session_id)
        return self._labels.for_session(session_id)

    def delete_label(self, label_id: int) -> None:
        if not self._labels.delete(label_id):
            raise NotFoundError(f"Label {label_id} does not exist.")

    def _known_spelling(self, rig: str) -> str:
        """Baselines are looked up by exact name, so "Rig A" must become "rig-a" again."""
        known = (s.rig for s in self._sessions.list() if rig_key(s.rig) == rig_key(rig))
        return next(known, rig)

    def _overview(
        self,
        session: Session,
        flags: dict[int, FlagCounts],
        totals: dict[int, IngestCounters],
    ) -> SessionOverview:
        quality = DataQuality(
            totals.get(session.id, IngestCounters()), flags.get(session.id, FlagCounts())
        )
        return SessionOverview(session, self._windows.span(session.id), quality)
