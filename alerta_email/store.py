"""Persistência local: deduplicação, fila de pendências e histórico."""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from .models import AlertItem, Classification, EmailMessage

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS processed (
    message_id TEXT PRIMARY KEY,
    first_seen TEXT NOT NULL,
    status TEXT NOT NULL,
    score INTEGER,
    urgency TEXT,
    subject TEXT,
    sender TEXT,
    detail TEXT
);

CREATE TABLE IF NOT EXISTS pending (
    message_id TEXT PRIMARY KEY,
    sender TEXT NOT NULL,
    subject TEXT NOT NULL,
    summary TEXT NOT NULL,
    urgency TEXT NOT NULL,
    score INTEGER NOT NULL,
    email_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'outro'
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    fetched INTEGER NOT NULL,
    skipped INTEGER NOT NULL,
    evaluated INTEGER NOT NULL,
    important INTEGER NOT NULL,
    notified INTEGER NOT NULL,
    status TEXT NOT NULL,
    detail TEXT
);
"""


class Store:
    def __init__(self, db_path: str | Path) -> None:
        path_text = str(db_path)
        if path_text == ":memory:":
            self.conn = sqlite3.connect(":memory:")
        else:
            path = Path(path_text)
            path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.commit()

    def _migrate(self) -> None:
        """Ajusta bancos criados por versões anteriores do projeto."""
        columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(pending)")}
        if "category" not in columns:
            self.conn.execute(
                "ALTER TABLE pending ADD COLUMN category TEXT NOT NULL DEFAULT 'outro'"
            )

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:  # pragma: no cover
            pass

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc_info) -> None:  # noqa: ANN002
        self.close()

    # -- emails processados -------------------------------------------------
    def is_processed(self, message_id: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM processed WHERE message_id = ?", (message_id,)
        ).fetchone()
        return row is not None

    def mark_processed(
        self,
        email: EmailMessage,
        status: str,
        classification: Classification | None = None,
        reason: str = "",
    ) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO processed
                (message_id, first_seen, status, score, urgency, subject, sender, detail)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                email.message_id,
                datetime.now().astimezone().isoformat(timespec="seconds"),
                status,
                classification.score if classification else None,
                classification.urgency if classification else None,
                email.subject,
                email.sender,
                reason,
            ),
        )
        self.conn.commit()

    # -- fila de pendências -------------------------------------------------
    def add_pending(self, item: AlertItem) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO pending
                (message_id, sender, subject, summary, urgency, score, email_date, created_at, category)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.message_id,
                item.sender,
                item.subject,
                item.summary,
                item.urgency,
                item.score,
                item.date.isoformat(timespec="seconds"),
                datetime.now().astimezone().isoformat(timespec="seconds"),
                item.category,
            ),
        )
        self.conn.commit()

    def pending_items(self) -> list[AlertItem]:
        rows = self.conn.execute(
            "SELECT * FROM pending ORDER BY email_date DESC"
        ).fetchall()
        items: list[AlertItem] = []
        for row in rows:
            try:
                date = datetime.fromisoformat(row["email_date"])
            except ValueError:
                date = datetime.now().astimezone()
            items.append(
                AlertItem(
                    message_id=row["message_id"],
                    sender=row["sender"],
                    subject=row["subject"],
                    summary=row["summary"],
                    urgency=row["urgency"],
                    score=int(row["score"]),
                    date=date,
                    category=row["category"] if "category" in row.keys() else "outro",
                )
            )
        return items

    def clear_pending(self, message_ids: list[str]) -> None:
        if not message_ids:
            return
        placeholders = ",".join("?" for _ in message_ids)
        self.conn.execute(
            f"DELETE FROM pending WHERE message_id IN ({placeholders})", message_ids
        )
        self.conn.commit()

    # -- metadados e histórico ---------------------------------------------
    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value)
        )
        self.conn.commit()

    def log_run(
        self,
        started_at: datetime,
        finished_at: datetime,
        fetched: int,
        skipped: int,
        evaluated: int,
        important: int,
        notified: int,
        status: str,
        detail: str = "",
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO runs
                (started_at, finished_at, fetched, skipped, evaluated, important,
                 notified, status, detail)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                started_at.isoformat(timespec="seconds"),
                finished_at.isoformat(timespec="seconds"),
                fetched,
                skipped,
                evaluated,
                important,
                notified,
                status,
                detail,
            ),
        )
        self.conn.commit()
