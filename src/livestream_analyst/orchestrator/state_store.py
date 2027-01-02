"""SQLite-backed store for finalized transcript segments.

WhisperLiveKit's /asr WebSocket resends its *entire* lines list on every
update (see docs/API.md), so a line's position in that list is the stable
key to upsert against - not an append-only log.
"""

import json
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
                speaker_confidence REAL,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS speaker_aliases (
                speaker_id INTEGER PRIMARY KEY,
                display_name TEXT,
                merged_into INTEGER
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pipeline_cursors (
                name TEXT PRIMARY KEY,
                last_seq INTEGER NOT NULL DEFAULT -1
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS summary_bullets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                segment_ids TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS stock_mentions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT NOT NULL,
                speaker_id INTEGER,
                segment_id INTEGER NOT NULL,
                quote TEXT,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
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
        speaker_confidence: float | None = None,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO segments (seq, speaker, text_hi, text_en, start_ts, end_ts, speaker_confidence, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(seq) DO UPDATE SET
                speaker=excluded.speaker,
                text_hi=excluded.text_hi,
                text_en=excluded.text_en,
                start_ts=excluded.start_ts,
                end_ts=excluded.end_ts,
                speaker_confidence=excluded.speaker_confidence,
                updated_at=excluded.updated_at
            """,
            (seq, speaker, text_hi, text_en, start_ts, end_ts, speaker_confidence),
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

    def rename_speaker(self, speaker_id: int, display_name: str) -> None:
        self._conn.execute(
            """
            INSERT INTO speaker_aliases (speaker_id, display_name, merged_into)
            VALUES (?, ?, NULL)
            ON CONFLICT(speaker_id) DO UPDATE SET display_name=excluded.display_name
            """,
            (speaker_id, display_name),
        )
        self._conn.commit()

    def merge_speaker(self, speaker_id: int, into_speaker_id: int) -> None:
        """Merge ``speaker_id`` into ``into_speaker_id``'s current canonical speaker.

        Resolves ``into_speaker_id`` to its own root first. This keeps most
        merges one hop, but a chain can still form if a speaker that already
        has followers is later merged into someone else - `_canonical_speaker_id`
        walks the full chain at read time, so correctness never depends on
        merges staying one hop.
        """
        aliases_by_id = self._aliases_by_id()
        target_root = self._canonical_speaker_id(into_speaker_id, aliases_by_id)
        source_root = self._canonical_speaker_id(speaker_id, aliases_by_id)
        if source_root == target_root:
            raise ValueError(f"speaker {speaker_id} is already merged into {target_root}")

        self._conn.execute(
            """
            INSERT INTO speaker_aliases (speaker_id, display_name, merged_into)
            VALUES (?, NULL, ?)
            ON CONFLICT(speaker_id) DO UPDATE SET merged_into=excluded.merged_into
            """,
            (speaker_id, target_root),
        )
        self._conn.commit()

    def resolve_speaker_aliases(self) -> dict[int, str]:
        """Resolved display name for every distinct, non-silence speaker id seen so far."""
        distinct_ids = [
            row["speaker"]
            for row in self._conn.execute(
                "SELECT DISTINCT speaker FROM segments WHERE speaker IS NOT NULL AND speaker != -2"
            ).fetchall()
        ]
        aliases_by_id = self._aliases_by_id()

        result: dict[int, str] = {}
        for speaker_id in distinct_ids:
            canonical_id = self._canonical_speaker_id(speaker_id, aliases_by_id)
            alias_row = aliases_by_id.get(canonical_id)
            display_name = alias_row["display_name"] if alias_row and alias_row["display_name"] else None
            result[speaker_id] = display_name or f"Speaker {canonical_id}"
        return result

    def _aliases_by_id(self) -> dict[int, sqlite3.Row]:
        return {
            row["speaker_id"]: row
            for row in self._conn.execute("SELECT * FROM speaker_aliases").fetchall()
        }

    @staticmethod
    def _canonical_speaker_id(speaker_id: int, aliases_by_id: dict[int, sqlite3.Row]) -> int:
        current = speaker_id
        seen: set[int] = set()
        while current in aliases_by_id and aliases_by_id[current]["merged_into"] is not None:
            if current in seen:
                break  # cycle guard; shouldn't happen, merges always resolve to a root
            seen.add(current)
            current = aliases_by_id[current]["merged_into"]
        return current

    def get_cursor(self, name: str) -> int:
        row = self._conn.execute(
            "SELECT last_seq FROM pipeline_cursors WHERE name = ?", (name,)
        ).fetchone()
        return row["last_seq"] if row else -1

    def set_cursor(self, name: str, value: int) -> None:
        self._conn.execute(
            """
            INSERT INTO pipeline_cursors (name, last_seq) VALUES (?, ?)
            ON CONFLICT(name) DO UPDATE SET last_seq=excluded.last_seq
            """,
            (name, value),
        )
        self._conn.commit()

    def add_summary_bullet(self, text: str, segment_ids: list[int]) -> None:
        self._conn.execute(
            "INSERT INTO summary_bullets (text, segment_ids) VALUES (?, ?)",
            (text, json.dumps(segment_ids)),
        )
        self._conn.commit()

    def recent_summary_bullets(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM summary_bullets ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        bullets = [dict(row) for row in rows]
        for bullet in bullets:
            bullet["segment_ids"] = json.loads(bullet["segment_ids"])
        return bullets

    def add_stock_mention(
        self,
        company: str,
        speaker_id: int | None,
        segment_id: int,
        quote: str | None,
        source: str,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO stock_mentions (company, speaker_id, segment_id, quote, source)
            VALUES (?, ?, ?, ?, ?)
            """,
            (company, speaker_id, segment_id, quote, source),
        )
        self._conn.commit()

    def recent_stock_mentions(self, limit: int = 500) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM stock_mentions ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
