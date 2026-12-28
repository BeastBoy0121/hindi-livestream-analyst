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
    sheet = workbook.active
    sheet.title = "Transcript"
    sheet.append(COLUMNS)
    for seg in segments:
        speaker = seg.get("speaker")
        confidence = seg.get("speaker_confidence")
        sheet.append([
            seg.get("seq"),
            (speaker_labels or {}).get(speaker, speaker),
            seg.get("text_hi"),
            seg.get("text_en"),
            seg.get("start_ts"),
            seg.get("end_ts"),
            confidence,
            "Yes" if confidence is not None and confidence < AMBIGUOUS_CONFIDENCE_THRESHOLD else "",
            seg.get("updated_at"),
        ])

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
            export_segments(store.all_segments(), excel_path, speaker_labels=store.resolve_speaker_aliases())
        except OSError as exc:
            logger.warning("excel export failed: %s", exc)
