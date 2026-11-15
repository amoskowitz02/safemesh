"""Persistent, thread-safe storage for gate decisions."""

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from guardrails.redact import redact_secrets

DEFAULT_DB = Path(__file__).resolve().parent.parent / "safemesh.db"


class DecisionLog:
    def __init__(self, db_path=DEFAULT_DB):
        self.connection = sqlite3.connect(str(db_path), timeout=10, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._create_table()

    def _create_table(self):
        with self._lock, self.connection:
            self.connection.execute("""CREATE TABLE IF NOT EXISTS decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL, sender TEXT NOT NULL,
                recipient TEXT NOT NULL, content TEXT NOT NULL,
                allowed INTEGER NOT NULL, reason TEXT NOT NULL
            )""")

    def record(self, message, allowed: bool, reason: str = ""):
        # Redaction is best-effort; short previews may still contain sensitive data.
        content, _ = redact_secrets(str(getattr(message, "content", "") or ""))
        reason, _ = redact_secrets(str(reason))
        timestamp = getattr(message, "timestamp", None) or datetime.now(timezone.utc)
        timestamp = timestamp.isoformat() if hasattr(timestamp, "isoformat") else str(timestamp)
        with self._lock, self.connection:
            self.connection.execute(
                "INSERT INTO decisions (timestamp, sender, recipient, content, allowed, reason) VALUES (?, ?, ?, ?, ?, ?)",
                (timestamp, str(getattr(message, "sender", "unknown")),
                 str(getattr(message, "recipient", "unknown")), content[:200], int(bool(allowed)), reason),
            )

    def recent(self, limit: int = 50):
        if not isinstance(limit, int) or limit < 0:
            raise ValueError("limit must be a non-negative integer")
        with self._lock:
            rows = self.connection.execute(
                "SELECT id, timestamp, sender, recipient, content, allowed, reason FROM decisions ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [{**dict(row), "allowed": bool(row["allowed"])} for row in rows]

    def close(self):
        with self._lock:
            self.connection.close()
