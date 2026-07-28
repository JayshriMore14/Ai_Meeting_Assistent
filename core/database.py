"""
SQLite persistence for Minute.

Two tables:
  meetings      — one row per processed meeting (transcript, summary, metadata)
  action_items  — one row per extracted task, linked to a meeting

Kept dependency-free (stdlib sqlite3 only) so the storage layer never
breaks even if optional AI packages aren't installed yet.
"""
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS meetings (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    title           TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    duration_secs   REAL,
    language        TEXT,
    transcript      TEXT,
    summary         TEXT,
    key_decisions   TEXT,   -- JSON-encoded list of strings
    source_filename TEXT
);

CREATE TABLE IF NOT EXISTS action_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id  INTEGER NOT NULL,
    task        TEXT NOT NULL,
    owner       TEXT,
    deadline    TEXT,       -- ISO date string, may be empty
    priority    TEXT DEFAULT 'Medium',
    status      TEXT DEFAULT 'Open',
    FOREIGN KEY (meeting_id) REFERENCES meetings (id) ON DELETE CASCADE
);
"""


@contextmanager
def get_conn():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)


@dataclass
class ActionItem:
    task: str
    owner: str = ""
    deadline: str = ""
    priority: str = "Medium"
    status: str = "Open"
    id: Optional[int] = None
    meeting_id: Optional[int] = None


@dataclass
class Meeting:
    title: str
    transcript: str
    summary: str
    key_decisions: list = field(default_factory=list)
    duration_secs: float = 0.0
    language: str = "en"
    source_filename: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    id: Optional[int] = None


def save_meeting(meeting: Meeting, action_items: list[ActionItem]) -> int:
    """Persist a meeting and its action items. Returns the new meeting id."""
    import json

    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO meetings
                (title, created_at, duration_secs, language, transcript,
                 summary, key_decisions, source_filename)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                meeting.title,
                meeting.created_at,
                meeting.duration_secs,
                meeting.language,
                meeting.transcript,
                meeting.summary,
                json.dumps(meeting.key_decisions),
                meeting.source_filename,
            ),
        )
        meeting_id = cur.lastrowid

        for item in action_items:
            conn.execute(
                """
                INSERT INTO action_items (meeting_id, task, owner, deadline, priority, status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (meeting_id, item.task, item.owner, item.deadline, item.priority, item.status),
            )

        return meeting_id


def list_meetings() -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT id, title, created_at, duration_secs FROM meetings ORDER BY created_at DESC"
        ).fetchall()


def get_meeting(meeting_id: int) -> Optional[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM meetings WHERE id = ?", (meeting_id,)
        ).fetchone()


def get_action_items(meeting_id: int) -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM action_items WHERE meeting_id = ? ORDER BY "
            "CASE priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, id",
            (meeting_id,),
        ).fetchall()


def update_action_item(item_id: int, **fields) -> None:
    """Update arbitrary columns on an action item, e.g. update_action_item(3, status='Done')."""
    if not fields:
        return
    columns = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [item_id]
    with get_conn() as conn:
        conn.execute(f"UPDATE action_items SET {columns} WHERE id = ?", values)


def delete_meeting(meeting_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM action_items WHERE meeting_id = ?", (meeting_id,))
        conn.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
