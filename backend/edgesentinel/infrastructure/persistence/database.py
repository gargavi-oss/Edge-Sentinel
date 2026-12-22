"""SQLite access: connection settings, transactions and versioned migrations."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

Migration = Callable[[sqlite3.Connection], None]


class Database:
    """Runs each operation on a connection borrowed from a pool.

    Ingest runs in its own process, so WAL mode matters: the API can read while
    ingest writes. ``timeout`` covers the brief moments two writers meet.

    Connections stay open on purpose. SQLite 3.51.0 and 3.51.1, which ship with
    some Python distributions, deadlock when threads keep opening and closing the
    same file: every request then hangs for ever.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._idle: list[sqlite3.Connection] = []
        self._pool_lock = threading.Lock()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        connection = self._borrow()
        try:
            yield connection
        finally:
            self._give_back(connection)

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """One transaction: committed on success, rolled back on any error."""
        connection = self._borrow()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            self._give_back(connection)

    def close(self) -> None:
        """Close the idle connections. Call it when no operation is running."""
        with self._pool_lock:
            while self._idle:
                self._idle.pop().close()

    def migrate(self) -> None:
        """Bring the schema up to date. Safe to run from several processes."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self.read() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
        with self.write() as connection:
            version = self._version(connection)
            if version > len(MIGRATIONS):
                raise RuntimeError(
                    f"{self._path} has schema v{version}, newer than this software "
                    f"(v{len(MIGRATIONS)}). Update the software."
                )
            for number, migration in enumerate(MIGRATIONS[version:], start=version + 1):
                migration(connection)
                connection.execute(f"PRAGMA user_version = {number}")

    def schema_version(self) -> int:
        with self.read() as connection:
            return self._version(connection)

    @staticmethod
    def _version(connection: sqlite3.Connection) -> int:
        return int(connection.execute("PRAGMA user_version").fetchone()[0])

    def _borrow(self) -> sqlite3.Connection:
        # Opening happens under the lock too, so no two threads ever do it at once.
        with self._pool_lock:
            return self._idle.pop() if self._idle else self._connect()

    def _give_back(self, connection: sqlite3.Connection) -> None:
        with self._pool_lock:
            self._idle.append(connection)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self._path,
            isolation_level=None,
            timeout=10,
            check_same_thread=False,  # the pool hands each one to a single user at a time
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA synchronous = NORMAL")
        return connection


def _v1_initial(connection: sqlite3.Connection) -> None:
    for statement in _V1_SCHEMA.split(";"):
        if statement.strip():
            connection.execute(statement)


# Band arrays are 31 little-endian u16, byte for byte as in the packet.
_V1_SCHEMA = """
CREATE TABLE session (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    kind                TEXT NOT NULL CHECK (kind IN ('commission', 'data', 'test')),
    rig                 TEXT NOT NULL,
    label               TEXT,
    speed_rpm           INTEGER,
    sensor_orientation  TEXT,
    fault_detail        TEXT,
    operator            TEXT,
    bitstream_version   TEXT,
    host_commit         TEXT,
    notes               TEXT,
    created_at          TEXT NOT NULL,
    ended_at            TEXT
);
CREATE TABLE feature_window (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES session(id),
    seq         INTEGER NOT NULL,
    ts_ms       INTEGER NOT NULL,
    rx_time     TEXT NOT NULL,
    temp_centi  INTEGER NOT NULL,
    flags       INTEGER NOT NULL,
    x_mean INTEGER NOT NULL, x_peak INTEGER NOT NULL, x_rms INTEGER NOT NULL, x_bands BLOB NOT NULL,
    y_mean INTEGER NOT NULL, y_peak INTEGER NOT NULL, y_rms INTEGER NOT NULL, y_bands BLOB NOT NULL,
    z_mean INTEGER NOT NULL, z_peak INTEGER NOT NULL, z_rms INTEGER NOT NULL, z_bands BLOB NOT NULL
);
CREATE INDEX ix_window_session_ts ON feature_window (session_id, ts_ms);
CREATE INDEX ix_window_session_flags ON feature_window (session_id, flags);
CREATE INDEX ix_window_rx ON feature_window (rx_time);
CREATE TABLE label (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES session(id),
    t_start_ms  INTEGER NOT NULL,
    t_end_ms    INTEGER NOT NULL CHECK (t_end_ms > t_start_ms),
    label       TEXT NOT NULL,
    author      TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX ix_label_session ON label (session_id, t_start_ms);
CREATE TABLE ingest_stats (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id         TEXT NOT NULL,
    session_id     INTEGER NOT NULL REFERENCES session(id),
    at             TEXT NOT NULL,
    packets        INTEGER NOT NULL,
    stored         INTEGER NOT NULL,
    crc_errors     INTEGER NOT NULL,
    resyncs        INTEGER NOT NULL,
    lost_seq       INTEGER NOT NULL,
    repeated_seq   INTEGER NOT NULL,
    device_resets  INTEGER NOT NULL,
    rejected_test  INTEGER NOT NULL,
    reconnects     INTEGER NOT NULL
);
CREATE INDEX ix_stats_session ON ingest_stats (session_id, run_id, id);
CREATE TABLE inference_result (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id       INTEGER NOT NULL REFERENCES session(id),
    at               TEXT NOT NULL,
    state            TEXT,
    score            REAL,
    threshold        REAL,
    label            TEXT,
    confidence       REAL,
    model_version    TEXT NOT NULL,
    windows_used     INTEGER NOT NULL,
    windows_skipped  TEXT NOT NULL
);
CREATE INDEX ix_inference_session ON inference_result (session_id, id);
CREATE TABLE alert (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id       INTEGER NOT NULL REFERENCES session(id),
    rig              TEXT NOT NULL,
    severity         TEXT NOT NULL CHECK (severity IN ('watch', 'alarm')),
    opened_at        TEXT NOT NULL,
    closed_at        TEXT,
    acknowledged_at  TEXT,
    acknowledged_by  TEXT,
    label            TEXT,
    peak_score       REAL NOT NULL,
    threshold        REAL NOT NULL
)
"""

# Append only. Never edit a migration that has been merged.
MIGRATIONS: tuple[Migration, ...] = (_v1_initial,)
