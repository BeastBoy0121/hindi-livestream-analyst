import os
from pathlib import Path

import openpyxl
import pytest

from livestream_analyst.export import excel_exporter

SEGMENTS = [
    {
        "seq": 0,
        "speaker": 1,
        "text_hi": "नमस्ते",
        "text_en": "hello",
        "start_ts": "0:00:00",
        "end_ts": "0:00:02",
        "updated_at": "2026-01-01 00:00:00",
    }
]


def test_export_writes_expected_columns_and_rows(tmp_path: Path):
    target = tmp_path / "notes.xlsx"

    result_path = excel_exporter.export_segments(SEGMENTS, target)

    assert result_path == target
    workbook = openpyxl.load_workbook(target)
    sheet = workbook.active
    assert [cell.value for cell in sheet[1]] == excel_exporter.COLUMNS
    assert sheet[2][2].value == "नमस्ते"
    assert sheet[2][3].value == "hello"


def test_export_falls_back_when_target_is_locked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    target = tmp_path / "notes.xlsx"
    excel_exporter.export_segments(SEGMENTS, target)  # create the "live" file first

    real_replace = os.replace

    def flaky_replace(src, dst):
        if Path(dst) == target:
            raise PermissionError("simulated: file open in Excel")
        return real_replace(src, dst)

    monkeypatch.setattr(excel_exporter.os, "replace", flaky_replace)

    result_path = excel_exporter.export_segments(SEGMENTS, target)

    assert result_path != target
    assert result_path.exists()
    assert result_path.parent == target.parent
    assert result_path.stem.startswith("notes_")
    assert target.exists()  # original untouched, not left half-written
