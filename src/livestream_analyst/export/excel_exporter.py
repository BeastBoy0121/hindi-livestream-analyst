"""Periodic Excel snapshot of the transcript, safe to run while the file is open."""

import asyncio
import logging
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl

from livestream_analyst.orchestrator.state_store import StateStore

logger = logging.getLogger(__name__)

COLUMNS = [
    "Seq", "Speaker", "Hindi", "English", "Start", "End",
    "Speaker Confidence", "Low Confidence?", "Updated At",
]

# A derived overlap-ratio proxy (see scripts/apply_wlk_patches.py), not a true
# model confidence - kept in sync by eye with the dashboard's equivalent
# AMBIGUOUS_THRESHOLD in web/static/index.html.
AMBIGUOUS_CONFIDENCE_THRESHOLD = 0.65


def export_segments(
    segments: list[dict[str, Any]],
    excel_path: str | Path,
    speaker_labels: dict[int, str] | None = None,
) -> Path:
    """Write segments to excel_path atomically.

    If excel_path is locked (e.g. open in Excel), falls back to a timestamped
    sibling file instead of failing the export. `speaker_labels` resolves raw
    speaker ids to a human-assigned display name (see StateStore.resolve_speaker_aliases);
    falls back to the raw id when not provided or the id has no alias.
    """
    workbook = openpyxl.Workbook()
    _write_transcript_sheet(workbook.active, segments, speaker_labels or {})
    return _save_workbook(workbook, excel_path)


SUMMARY_COLUMNS = ["Id", "Text", "Segment Ids", "Created At"]
STOCK_MENTION_COLUMNS = ["Id", "Company", "Speaker", "Segment Id", "Quote", "Source", "Created At"]


def export_workbook(
    store: StateStore,
    excel_path: str | Path,
    speaker_labels: dict[int, str] | None = None,
) -> Path:
    """Write Transcript + Summary + Stock Mentions sheets into one workbook."""
    labels = speaker_labels if speaker_labels is not None else store.resolve_speaker_aliases()

    workbook = openpyxl.Workbook()
    _write_transcript_sheet(workbook.active, store.all_segments(), labels)

    summary_sheet = workbook.create_sheet("Summary")
    summary_sheet.append(SUMMARY_COLUMNS)
    for bullet in reversed(store.recent_summary_bullets()):
        summary_sheet.append([
            bullet.get("id"),
            bullet.get("text"),
            ", ".join(str(sid) for sid in bullet.get("segment_ids", [])),
            bullet.get("created_at"),
        ])

    mentions_sheet = workbook.create_sheet("Stock Mentions")
    mentions_sheet.append(STOCK_MENTION_COLUMNS)
    for mention in reversed(store.recent_stock_mentions()):
        speaker = mention.get("speaker_id")
        mentions_sheet.append([
            mention.get("id"),
            mention.get("company"),
            labels.get(speaker, speaker),
            mention.get("segment_id"),
            mention.get("quote"),
            mention.get("source"),
            mention.get("created_at"),
        ])

    return _save_workbook(workbook, excel_path)


def _write_transcript_sheet(sheet, segments: list[dict[str, Any]], speaker_labels: dict[int, str]) -> None:
    sheet.title = "Transcript"
    sheet.append(COLUMNS)
    for seg in segments:
        speaker = seg.get("speaker")
        confidence = seg.get("speaker_confidence")
        sheet.append([
            seg.get("seq"),
            speaker_labels.get(speaker, speaker),
            seg.get("text_hi"),
            seg.get("text_en"),
            seg.get("start_ts"),
            seg.get("end_ts"),
            confidence,
            "Yes" if confidence is not None and confidence < AMBIGUOUS_CONFIDENCE_THRESHOLD else "",
            seg.get("updated_at"),
        ])


def _save_workbook(workbook: openpyxl.Workbook, excel_path: str | Path) -> Path:
    target = Path(excel_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    tmp_fd, tmp_name = tempfile.mkstemp(suffix=".xlsx", dir=target.parent)
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    workbook.save(tmp_path)

    try:
        os.replace(tmp_path, target)
        return target
    except PermissionError:
        fallback = target.with_name(f"{target.stem}_{datetime.now():%Y%m%d_%H%M%S}{target.suffix}")
        os.replace(tmp_path, fallback)
        logger.warning("%s is locked; wrote snapshot to %s instead", target, fallback)
        return fallback


async def run_export_loop(store: StateStore, excel_path: str | Path, interval_seconds: float) -> None:
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            export_workbook(store, excel_path)
        except OSError as exc:
            logger.warning("excel export failed: %s", exc)
