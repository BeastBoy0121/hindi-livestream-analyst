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

COLUMNS = ["Seq", "Speaker", "Hindi", "English", "Start", "End", "Updated At"]


def export_segments(segments: list[dict[str, Any]], excel_path: str | Path) -> Path:
    """Write segments to excel_path atomically.

    If excel_path is locked (e.g. open in Excel), falls back to a timestamped
    sibling file instead of failing the export.
    """
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Transcript"
    sheet.append(COLUMNS)
    for seg in segments:
        sheet.append([
            seg.get("seq"),
            seg.get("speaker"),
            seg.get("text_hi"),
            seg.get("text_en"),
            seg.get("start_ts"),
            seg.get("end_ts"),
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
            export_segments(store.all_segments(), excel_path)
        except OSError as exc:
            logger.warning("excel export failed: %s", exc)
