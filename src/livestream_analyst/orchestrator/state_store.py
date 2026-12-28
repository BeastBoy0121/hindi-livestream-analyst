"""SQLite-backed store for finalized transcript segments.

WhisperLiveKit's /asr WebSocket resends its *entire* lines list on every
update (see docs/API.md), so a line's position in that list is the stable
key to upsert against - not an append-only log.
"""

import sqlite3
from pathlib import Path
from typing import Any, Self


class StateStore:
    def __init__(self, db_path: str | Path) -> None:
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS segments (
                seq INTEGER PRIMARY KEY,
                speaker INTEGER,
                text_hi TEXT NOT NULL,
                text_en TEXT,
                start_ts TEXT,
                end_ts TEXT,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        self._conn.commit()

    def upsert_segment(
        self,
        seq: int,
        speaker: int | None,
        text_hi: str,
        text_en: str | None,
        start_ts: str | None,
        end_ts: str | None,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO segments (seq, speaker, text_hi, text_en, start_ts, end_ts, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(seq) DO UPDATE SET
                speaker=excluded.speaker,
                text_hi=excluded.text_hi,
                text_en=excluded.text_en,
                start_ts=excluded.start_ts,
                end_ts=excluded.end_ts,
                updated_at=excluded.updated_at
            """,
            (seq, speaker, text_hi, text_en, start_ts, end_ts),
        )
        self._conn.commit()

    def recent_segments(self, since_seq: int = -1) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM segments WHERE seq > ? ORDER BY seq", (since_seq,)
        ).fetchall()
        return [dict(row) for row in rows]

    def all_segments(self) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT * FROM segments ORDER BY seq").fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
