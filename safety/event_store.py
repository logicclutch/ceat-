"""Keep alerts in a small SQLite database, grouped into events.

An event is one incident. Alerts of the same kind on the same camera, each
within 2 minutes of the one before, are one event. Every alert is still kept.

The check programs and the web page all open the same file. SQLite lets only
one of them write at a time, and the others wait their turn.
"""

import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from safety.event_counts import event_kind

FILE_NAME = "events.db"
SAME_EVENT_GAP = timedelta(minutes=2)
WAIT_SECONDS = 10  # how long to wait for another program that is writing

TABLES = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    time TEXT NOT NULL,
    last_time TEXT NOT NULL,
    camera TEXT NOT NULL,
    area TEXT NOT NULL,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    score REAL NOT NULL,
    alerts INTEGER NOT NULL DEFAULT 1,
    photo TEXT NOT NULL DEFAULT '',
    spot_x REAL,
    spot_y REAL,
    review TEXT NOT NULL DEFAULT 'new' CHECK (review IN ('new', 'confirmed', 'false_alarm')),
    reviewed_by TEXT,
    reviewed_at TEXT
);
CREATE INDEX IF NOT EXISTS events_by_time ON events (time);
CREATE INDEX IF NOT EXISTS events_by_camera ON events (camera, kind, last_time);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES events (id),
    time TEXT NOT NULL,
    label TEXT NOT NULL,
    score REAL NOT NULL
);
"""


class EventStore:
    def __init__(self, folder: str | Path):
        Path(folder).mkdir(parents=True, exist_ok=True)
        self.path = Path(folder) / FILE_NAME
        with closing(self._connect()) as db:
            # WAL lets the web page read while a check is writing.
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(TABLES)

    def add(
        self,
        time: datetime,
        camera: str,
        area: str,
        label: str,
        score: float,
        spot: tuple[float, float] | None = None,
    ) -> int | None:
        """Save one alert. Return the new event's ID, or None if it joined an event.

        `spot` is where it happened in the picture, as parts of its width and height.
        """
        kind = event_kind(label)
        now = stamp(time)
        with self._writing() as db:
            event = db.execute(
                "SELECT id FROM events WHERE camera = ? AND kind = ?"
                " AND last_time >= ? AND time <= ? ORDER BY last_time DESC LIMIT 1",
                (camera, kind, stamp(time - SAME_EVENT_GAP), now),
            ).fetchone()
            if event is None:
                x, y = spot if spot is not None else (None, None)
                event_id = db.execute(
                    "INSERT INTO events (time, last_time, camera, area, kind, label, score,"
                    " spot_x, spot_y) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (now, now, camera, area, kind, label, score, x, y),
                ).lastrowid
            else:
                event_id = event["id"]
                db.execute(
                    "UPDATE events SET last_time = MAX(last_time, ?), score = MAX(score, ?),"
                    " alerts = alerts + 1 WHERE id = ?",
                    (now, score, event_id),
                )
            db.execute(
                "INSERT INTO alerts (event_id, time, label, score) VALUES (?, ?, ?, ?)",
                (event_id, now, label, score),
            )
        return event_id if event is None else None

    def set_photo(self, event_id: int, photo: str) -> None:
        with self._writing() as db:
            db.execute("UPDATE events SET photo = ? WHERE id = ?", (photo, event_id))

    def rename_camera(self, old: str, new: str) -> None:
        """Move a camera's past events to its new name, so its counts carry on."""
        with self._writing() as db:
            db.execute("UPDATE events SET camera = ? WHERE camera = ?", (new, old))

    def set_review(self, event_id: int, review: str, who: str, time: datetime) -> dict | None:
        """Mark an event as confirmed, a false alarm, or new again. None if it does not exist."""
        with self._writing() as db:
            db.execute(
                "UPDATE events SET review = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                (review, who, stamp(time), event_id),
            )
            row = db.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return dict(row) if row is not None else None

    def between(self, start: datetime, end: datetime) -> list[dict]:
        """Events that started from `start` up to, but not including, `end`. Oldest first."""
        return self._read(
            "SELECT * FROM events WHERE time >= ? AND time < ? ORDER BY time, id",
            (stamp(start), stamp(end)),
        )

    def newest(
        self, limit: int, area: str | None = None, kinds: list[str] | None = None
    ) -> list[dict]:
        """The newest events, newest first, from one area and some kinds if given."""
        where = []
        values: list = []
        if area is not None:
            where.append("area = ?")
            values.append(area)
        if kinds:
            where.append(f"kind IN ({', '.join('?' * len(kinds))})")
            values.extend(kinds)
        query = "SELECT * FROM events"
        if where:
            query += " WHERE " + " AND ".join(where)
        query += " ORDER BY time DESC, id DESC LIMIT ?"
        return self._read(query, (*values, limit))

    def _read(self, query: str, values: tuple) -> list[dict]:
        with closing(self._connect()) as db:
            return [dict(row) for row in db.execute(query, values)]

    def _connect(self) -> sqlite3.Connection:
        # isolation_level=None: we start and end each write ourselves, in _writing.
        db = sqlite3.connect(self.path, timeout=WAIT_SECONDS, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def _writing(self):
        """A write that takes the lock first, so no other program changes things between
        our read and our write. Everything is saved at the end, or nothing on an error."""
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")


def stamp(time: datetime) -> str:
    """The time as text, e.g. "2026-12-24T10:00:00". Text in this form sorts in time order."""
    return time.isoformat(timespec="seconds")
