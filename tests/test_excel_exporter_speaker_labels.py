from pathlib import Path

import openpyxl

from livestream_analyst.export import excel_exporter

SEGMENTS = [
    {
        "seq": 0,
        "speaker": 1,
        "text_hi": "x",
        "text_en": "x",
        "start_ts": "0:00:00",
        "end_ts": "0:00:02",
        "speaker_confidence": 0.9,
        "updated_at": "2026-01-01 00:00:00",
    },
    {
        "seq": 1,
        "speaker": 2,
        "text_hi": "x",
        "text_en": "x",
        "start_ts": "0:00:02",
        "end_ts": "0:00:04",
        "speaker_confidence": 0.5,
        "updated_at": "2026-01-01 00:00:01",
    },
]


def test_speaker_labels_resolve_the_speaker_column(tmp_path: Path):
    target = tmp_path / "notes.xlsx"

    excel_exporter.export_segments(SEGMENTS, target, speaker_labels={1: "Anchor"})

    sheet = openpyxl.load_workbook(target).active
    assert sheet[2][1].value == "Anchor"
    assert sheet[3][1].value == 2  # no alias for speaker 2 - falls back to the raw id


def test_without_speaker_labels_uses_raw_speaker_id(tmp_path: Path):
    target = tmp_path / "notes.xlsx"

    excel_exporter.export_segments(SEGMENTS, target)

    sheet = openpyxl.load_workbook(target).active
    assert sheet[2][1].value == 1


def test_low_confidence_flag_set_only_below_threshold(tmp_path: Path):
    target = tmp_path / "notes.xlsx"

    excel_exporter.export_segments(SEGMENTS, target)

    sheet = openpyxl.load_workbook(target).active
    columns = excel_exporter.COLUMNS
    confidence_col = columns.index("Speaker Confidence")
    flag_col = columns.index("Low Confidence?")

    assert sheet[2][confidence_col].value == 0.9
    assert not sheet[2][flag_col].value  # openpyxl round-trips "" as None
    assert sheet[3][confidence_col].value == 0.5
    assert sheet[3][flag_col].value == "Yes"
