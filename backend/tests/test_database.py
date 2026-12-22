from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from edgesentinel.infrastructure.persistence.database import Database


@pytest.fixture
def database(tmp_path: Path) -> Database:
    db = Database(tmp_path / "test.db")
    db.migrate()
    return db


def test_connections_are_reused_never_reopened(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reopening per query deadlocks SQLite 3.51.0 and hung the whole API."""
    opened = 0
    connect = sqlite3.connect

    def counting(*args: object, **kwargs: object) -> sqlite3.Connection:
        nonlocal opened
        opened += 1
        return connect(*args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(sqlite3, "connect", counting)

    def work() -> None:
        for _ in range(100):
            with database.read() as c:
                c.execute("SELECT COUNT(*) FROM session").fetchone()

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads)
    assert opened <= 8


def test_a_failed_write_leaves_a_clean_connection(database: Database) -> None:
    insert = "INSERT INTO session (kind, rig, created_at) VALUES ('test', 'r', 'now')"
    with pytest.raises(ValueError), database.write() as c:
        c.execute(insert)
        raise ValueError
    with database.read() as c:
        assert not c.in_transaction
        assert c.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0
    with database.write() as c:
        c.execute(insert)
    with database.read() as c:
        assert c.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 1
