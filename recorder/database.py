"""
database.py — Lightweight SQLite persistence for movement scores.

Privacy guarantee: Only scalar float scores and their UTC timestamps
are written. No images, video, or personally identifiable data are stored.
"""

import os
import sqlite3
from datetime import datetime, timezone

# Resolve path relative to the project root (two levels up from this file)
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(_PROJECT_ROOT, "data", "movement.db")

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS movement (
    timestamp TEXT NOT NULL,
    score     REAL NOT NULL
)
"""


def _get_connection() -> sqlite3.Connection:
    """Open a connection and ensure the schema exists."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(_CREATE_TABLE)
    conn.commit()
    return conn


def insert_score(score: float) -> None:
    """
    Persist one movement score with the current UTC timestamp.

    Privacy note: only the numeric score is stored — no raw pixel data.
    """
    ts = datetime.now(timezone.utc).isoformat()
    conn = _get_connection()
    try:
        conn.execute("INSERT INTO movement (timestamp, score) VALUES (?, ?)", (ts, score))
        conn.commit()
    finally:
        conn.close()


def fetch_recent(hours: float = 8.0) -> list[tuple[str, float]]:
    """Return movement rows from the last `hours` hours, oldest first."""
    from datetime import timedelta
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    conn = _get_connection()
    try:
        rows = conn.execute(
            "SELECT timestamp, score FROM movement WHERE timestamp >= ? ORDER BY timestamp",
            (cutoff,),
        ).fetchall()
    finally:
        conn.close()
    return rows


def fetch_all() -> list[tuple[str, float]]:
    """Return all movement rows, oldest first."""
    conn = _get_connection()
    try:
        rows = conn.execute(
            "SELECT timestamp, score FROM movement ORDER BY timestamp"
        ).fetchall()
    finally:
        conn.close()
    return rows
