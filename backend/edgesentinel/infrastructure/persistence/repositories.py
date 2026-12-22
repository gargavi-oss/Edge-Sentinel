"""SQLite implementations of the repository ports."""

from __future__ import annotations

import json
import sqlite3
import struct
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict, fields
from datetime import UTC, datetime

import numpy as np

from edgesentinel.application.ports import BucketQuery
from edgesentinel.domain import icd
from edgesentinel.domain.icd import Axis, Flags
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
    MachineState,
    Session,
    SessionDraft,
    SessionKind,
    SessionSpan,
    StateTransition,
    TrendPoint,
)
from edgesentinel.domain.packet import AxisFeatures, FeaturesPacket
from edgesentinel.infrastructure.persistence.database import Database

_BANDS = struct.Struct(f"<{icd.NUM_BANDS}H")
_COUNTER_COLUMNS = tuple(f.name for f in fields(IngestCounters))
_EXCLUDED = int(icd.FLAGS_EXCLUDED_FROM_INFERENCE)
_PAGE = 2000


def _to_text(at: datetime) -> str:
    """Fixed-width UTC ISO 8601, so text order is time order."""
    return at.astimezone(UTC).isoformat(timespec="milliseconds")


def _to_time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _to_optional_time(text: str | None) -> datetime | None:
    return None if text is None else _to_time(text)


def _insert(connection: sqlite3.Connection, table: str, values: Mapping[str, object]) -> int:
    """Insert one row. Table and column names come only from this module."""
    columns = ", ".join(values)
    marks = ", ".join("?" * len(values))
    cursor = connection.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


class SqliteSessionRepository:
    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, draft: SessionDraft, created_at: datetime) -> Session:
        values = {f.name: getattr(draft, f.name) for f in fields(SessionDraft)}
        with self._db.write() as c:
            session_id = _insert(
                c,
                "session",
                {**values, "kind": draft.kind.value, "created_at": _to_text(created_at)},
            )
        return Session(id=session_id, created_at=created_at, **values)

    def get(self, session_id: int) -> Session | None:
        with self._db.read() as c:
            row = c.execute("SELECT * FROM session WHERE id = ?", (session_id,)).fetchone()
        return self._map(row) if row else None

    def list(self) -> list[Session]:
        with self._db.read() as c:
            rows = c.execute("SELECT * FROM session ORDER BY id DESC").fetchall()
        return [self._map(row) for row in rows]

    def end(self, session_id: int, ended_at: datetime) -> None:
        with self._db.write() as c:
            c.execute(
                "UPDATE session SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
                (_to_text(ended_at), session_id),
            )

    @staticmethod
    def _map(row: sqlite3.Row) -> Session:
        values = dict(row)
        values["kind"] = SessionKind(values["kind"])
        values["created_at"] = _to_time(values["created_at"])
        values["ended_at"] = _to_optional_time(values["ended_at"])
        return Session(**values)


class SqliteWindowRepository:
    _INSERT = (
        "INSERT INTO feature_window (session_id, seq, ts_ms, rx_time, temp_centi, flags, "
        + ", ".join(f"{a}_{f}" for a in icd.AXES for f in ("mean", "peak", "rms", "bands"))
        + f") VALUES ({', '.join('?' * 18)})"
    )

    def __init__(self, database: Database) -> None:
        self._db = database

    def add_many(self, session_id: int, packets: Sequence[tuple[FeaturesPacket, datetime]]) -> None:
        rows = [self._row(session_id, packet, rx_time) for packet, rx_time in packets]
        with self._db.write() as c:
            c.executemany(self._INSERT, rows)

    def latest(self, session_id: int | None = None) -> FeatureWindow | None:
        where, args = ("WHERE session_id = ?", (session_id,)) if session_id else ("", ())
        with self._db.read() as c:
            row = c.execute(
                f"SELECT * FROM feature_window {where} ORDER BY id DESC LIMIT 1", args
            ).fetchone()
        return self._map(row) if row else None

    def after(self, session_id: int, after_id: int, limit: int) -> list[FeatureWindow]:
        with self._db.read() as c:
            rows = c.execute(
                "SELECT * FROM feature_window WHERE id > ? AND session_id = ? ORDER BY id LIMIT ?",
                (after_id, session_id, limit),
            ).fetchall()
        return [self._map(row) for row in rows]

    def sample(self, session_ids: Sequence[int], limit: int) -> list[FeatureWindow]:
        """Up to ``limit`` usable windows, evenly spread over the sessions."""
        if not session_ids:
            return []
        marks = ", ".join("?" * len(session_ids))
        where = f"session_id IN ({marks}) AND flags & {_EXCLUDED} = 0"
        with self._db.read() as c:
            total = c.execute(
                f"SELECT COUNT(*) FROM feature_window WHERE {where}", tuple(session_ids)
            ).fetchone()[0]
            step = max(1, -(-total // limit))
            rows = c.execute(
                f"SELECT * FROM (SELECT *, ROW_NUMBER() OVER (ORDER BY id) AS n "
                f"FROM feature_window WHERE {where}) WHERE (n - 1) % ? = 0",
                (*session_ids, step),
            ).fetchall()
        return [self._map(row) for row in rows]

    def iterate(self, session_id: int) -> Iterator[FeatureWindow]:
        """Page through a session without holding a read transaction open."""
        cursor = 0
        while page := self.after(session_id, cursor, _PAGE):
            yield from page
            cursor = page[-1].id

    def count_since(self, since: datetime) -> int:
        with self._db.read() as c:
            row = c.execute(
                "SELECT COUNT(*) FROM feature_window WHERE rx_time >= ?", (_to_text(since),)
            ).fetchone()
        return int(row[0])

    def span(self, session_id: int) -> SessionSpan | None:
        # Separate subqueries let SQLite answer each one from an index end.
        with self._db.read() as c:
            row = c.execute(
                """
                SELECT
                  (SELECT MIN(ts_ms) FROM feature_window WHERE session_id = :s),
                  (SELECT MAX(ts_ms) FROM feature_window WHERE session_id = :s),
                  (SELECT rx_time FROM feature_window WHERE session_id = :s ORDER BY id LIMIT 1),
                  (SELECT rx_time FROM feature_window WHERE session_id = :s
                   ORDER BY id DESC LIMIT 1)
                """,
                {"s": session_id},
            ).fetchone()
        if row[0] is None:
            return None
        return SessionSpan(row[0], row[1], _to_time(row[2]), _to_time(row[3]))

    def flag_counts(self, session_id: int | None = None) -> dict[int, FlagCounts]:
        where, args = ("WHERE session_id = ?", (session_id,)) if session_id else ("", ())
        with self._db.read() as c:
            rows = c.execute(
                f"SELECT session_id, flags, COUNT(*) FROM feature_window {where} "
                "GROUP BY session_id, flags",
                args,
            ).fetchall()
        by_session: dict[int, dict[int, int]] = {}
        for sid, flags, count in rows:
            by_session.setdefault(sid, {})[flags] = count

        def having(histogram: dict[int, int], mask: int) -> int:
            return sum(count for flags, count in histogram.items() if flags & mask)

        return {
            sid: FlagCounts(
                total=sum(histogram.values()),
                sat=having(histogram, Flags.SAT),
                ovr=having(histogram, Flags.OVR),
                temp_err=having(histogram, Flags.TEMP_ERR),
                test=having(histogram, Flags.TEST),
                excluded=having(histogram, _EXCLUDED),
            )
            for sid, histogram in by_session.items()
        }

    def trend(self, query: BucketQuery) -> list[TrendPoint]:
        where, args = self._bucket_filter(query)
        with self._db.read() as c:
            rows = c.execute(
                f"""
                SELECT MIN(ts_ms),
                       AVG(x_rms), AVG(y_rms), AVG(z_rms),
                       MAX(x_peak), MAX(y_peak), MAX(z_peak),
                       AVG(NULLIF(temp_centi, {icd.TEMP_INVALID})),
                       COUNT(*), SUM(flags & {_EXCLUDED} != 0)
                FROM feature_window WHERE {where}
                GROUP BY (ts_ms - :start) / :bucket ORDER BY 1
                """,
                args,
            ).fetchall()
        return [
            TrendPoint(r[0], (r[1], r[2], r[3]), (r[4], r[5], r[6]), r[7], r[8], r[9]) for r in rows
        ]

    def band_history(self, query: BucketQuery) -> list[tuple[int, Mapping[Axis, list[float]]]]:
        where, args = self._bucket_filter(query)
        with self._db.read() as c:
            rows = c.execute(
                f"SELECT ts_ms, x_bands, y_bands, z_bands FROM feature_window "
                f"WHERE {where} ORDER BY ts_ms",
                args,
            ).fetchall()
        if not rows:
            return []
        times = np.array([r[0] for r in rows])
        bands = np.frombuffer(b"".join(r[1] + r[2] + r[3] for r in rows), dtype="<u2").reshape(
            len(rows), 3, icd.NUM_BANDS
        )
        starts = np.flatnonzero(
            np.diff((times - query.start_ms) // query.bucket_ms, prepend=np.int64(-1))
        )
        counts = np.diff(starts, append=len(rows))
        means = np.add.reduceat(bands.astype(np.float64), starts, axis=0) / counts[:, None, None]
        return [
            (int(times[start]), {axis: mean[i].tolist() for i, axis in enumerate(icd.AXES)})
            for start, mean in zip(starts, means, strict=True)
        ]

    @staticmethod
    def _bucket_filter(query: BucketQuery) -> tuple[str, dict[str, object]]:
        where = "session_id = :session AND ts_ms BETWEEN :start AND :end"
        args: dict[str, object] = {
            "session": query.session_id,
            "start": query.start_ms,
            "end": query.end_ms,
            "bucket": query.bucket_ms,
        }
        if query.rx_since is not None:
            where += " AND rx_time >= :rx_since"
            args["rx_since"] = _to_text(query.rx_since)
        return where, args

    @staticmethod
    def _row(session_id: int, packet: FeaturesPacket, rx_time: datetime) -> tuple[object, ...]:
        row: list[object] = [
            session_id,
            packet.seq,
            packet.ts_ms,
            _to_text(rx_time),
            packet.temp_centi,
            packet.flags,
        ]
        for name in icd.AXES:
            axis = packet.axis(name)
            row += [axis.mean, axis.peak, axis.rms, _BANDS.pack(*axis.bands)]
        return tuple(row)

    @staticmethod
    def _map(row: sqlite3.Row) -> FeatureWindow:
        x, y, z = (
            AxisFeatures(
                row[f"{a}_mean"],
                row[f"{a}_peak"],
                row[f"{a}_rms"],
                _BANDS.unpack(row[f"{a}_bands"]),
            )
            for a in icd.AXES
        )
        packet = FeaturesPacket(row["seq"], row["ts_ms"], row["temp_centi"], row["flags"], x, y, z)
        return FeatureWindow(row["id"], row["session_id"], _to_time(row["rx_time"]), packet)


class SqliteLabelRepository:
    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, draft: LabelDraft, created_at: datetime) -> Label:
        values = asdict(draft)
        with self._db.write() as c:
            label_id = _insert(c, "label", {**values, "created_at": _to_text(created_at)})
        return Label(id=label_id, created_at=created_at, **values)

    def for_session(self, session_id: int) -> list[Label]:
        with self._db.read() as c:
            rows = c.execute(
                "SELECT * FROM label WHERE session_id = ? ORDER BY t_start_ms, id", (session_id,)
            ).fetchall()
        return [Label(**{**dict(r), "created_at": _to_time(r["created_at"])}) for r in rows]

    def delete(self, label_id: int) -> bool:
        with self._db.write() as c:
            return c.execute("DELETE FROM label WHERE id = ?", (label_id,)).rowcount > 0


class SqliteIngestStatsRepository:
    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, stats: IngestStats) -> None:
        with self._db.write() as c:
            _insert(
                c,
                "ingest_stats",
                {
                    "run_id": stats.run_id,
                    "session_id": stats.session_id,
                    "at": _to_text(stats.at),
                    **asdict(stats.counters),
                },
            )

    def latest(self) -> IngestStats | None:
        with self._db.read() as c:
            row = c.execute("SELECT * FROM ingest_stats ORDER BY id DESC LIMIT 1").fetchone()
        return self._map(row) if row else None

    def history(self, session_id: int, limit: int) -> list[IngestStats]:
        with self._db.read() as c:
            rows = c.execute(
                "SELECT * FROM ingest_stats WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        return [self._map(row) for row in reversed(rows)]

    def totals(self, session_id: int | None = None) -> dict[int, IngestCounters]:
        """Rows are cumulative per run: take each run's last row, then add runs up."""
        where, args = ("WHERE session_id = ?", (session_id,)) if session_id else ("", ())
        with self._db.read() as c:
            rows = c.execute(
                "SELECT * FROM ingest_stats WHERE id IN "
                f"(SELECT MAX(id) FROM ingest_stats {where} GROUP BY session_id, run_id)",
                args,
            ).fetchall()
        totals: dict[int, IngestCounters] = {}
        for stats in map(self._map, rows):
            totals[stats.session_id] = (
                totals.get(stats.session_id, IngestCounters()) + stats.counters
            )
        return totals

    @staticmethod
    def _map(row: sqlite3.Row) -> IngestStats:
        counters = IngestCounters(**{name: row[name] for name in _COUNTER_COLUMNS})
        return IngestStats(row["run_id"], row["session_id"], _to_time(row["at"]), counters)


class SqliteInferenceRepository:
    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, result: InferenceResult) -> None:
        a = result.assessment
        with self._db.write() as c:
            _insert(
                c,
                "inference_result",
                {
                    "session_id": result.session_id,
                    "at": _to_text(result.at),
                    "state": result.state.value if result.state else None,
                    "score": a.score if a else None,
                    "threshold": a.threshold if a else None,
                    "label": a.label if a else None,
                    "confidence": a.confidence if a else None,
                    "model_version": result.model_version,
                    "windows_used": result.windows_used,
                    "windows_skipped": json.dumps(dict(result.windows_skipped)),
                },
            )

    def latest(self, session_id: int) -> InferenceResult | None:
        with self._db.read() as c:
            row = c.execute(
                "SELECT * FROM inference_result WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        assessment = None
        if row["score"] is not None:
            assessment = Assessment(row["score"], row["threshold"], row["label"], row["confidence"])
        return InferenceResult(
            at=_to_time(row["at"]),
            session_id=row["session_id"],
            state=MachineState(row["state"]) if row["state"] else None,
            assessment=assessment,
            model_version=row["model_version"],
            windows_used=row["windows_used"],
            windows_skipped=json.loads(row["windows_skipped"]),
        )


class SqliteAlertRepository:
    """At most one alert is open at a time: there is one live machine."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def open(self, transition: StateTransition) -> None:
        with self._db.write() as c:
            _insert(
                c,
                "alert",
                {
                    "session_id": transition.session_id,
                    "rig": transition.rig,
                    "severity": transition.current.value,
                    "opened_at": _to_text(transition.at),
                    "label": transition.assessment.label,
                    "peak_score": transition.assessment.score,
                    "threshold": transition.assessment.threshold,
                },
            )

    def escalate(self, transition: StateTransition) -> None:
        with self._db.write() as c:
            c.execute(
                "UPDATE alert SET severity = ?, label = COALESCE(?, label), "
                "peak_score = MAX(peak_score, ?) WHERE closed_at IS NULL",
                (
                    transition.current.value,
                    transition.assessment.label,
                    transition.assessment.score,
                ),
            )

    def raise_peak(self, score: float) -> None:
        with self._db.write() as c:
            c.execute(
                "UPDATE alert SET peak_score = ? WHERE closed_at IS NULL AND peak_score < ?",
                (score, score),
            )

    def close_open(self, at: datetime) -> None:
        with self._db.write() as c:
            c.execute("UPDATE alert SET closed_at = ? WHERE closed_at IS NULL", (_to_text(at),))

    def list(self, limit: int) -> list[Alert]:
        with self._db.read() as c:
            rows = c.execute("SELECT * FROM alert ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._map(row) for row in rows]

    def get(self, alert_id: int) -> Alert | None:
        with self._db.read() as c:
            row = c.execute("SELECT * FROM alert WHERE id = ?", (alert_id,)).fetchone()
        return self._map(row) if row else None

    def acknowledge(self, alert_id: int, at: datetime, by: str | None) -> None:
        with self._db.write() as c:
            c.execute(
                "UPDATE alert SET acknowledged_at = ?, acknowledged_by = ? "
                "WHERE id = ? AND acknowledged_at IS NULL",
                (_to_text(at), by, alert_id),
            )

    @staticmethod
    def _map(row: sqlite3.Row) -> Alert:
        return Alert(
            id=row["id"],
            session_id=row["session_id"],
            rig=row["rig"],
            severity=MachineState(row["severity"]),
            opened_at=_to_time(row["opened_at"]),
            closed_at=_to_optional_time(row["closed_at"]),
            acknowledged_at=_to_optional_time(row["acknowledged_at"]),
            acknowledged_by=row["acknowledged_by"],
            label=row["label"],
            peak_score=row["peak_score"],
            threshold=row["threshold"],
        )
