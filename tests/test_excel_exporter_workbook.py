from pathlib import Path

import openpyxl

from livestream_analyst.export import excel_exporter
from livestream_analyst.orchestrator.state_store import StateStore


def test_export_workbook_writes_all_three_sheets(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="x", text_en="x", start_ts=None, end_ts=None)
        store.add_summary_bullet("market opened flat", [0])
        store.add_stock_mention(company="Reliance Industries", speaker_id=1, segment_id=0, quote="x", source="dictionary")

        target = tmp_path / "notes.xlsx"
        excel_exporter.export_workbook(store, target)

        workbook = openpyxl.load_workbook(target)
        assert workbook.sheetnames == ["Transcript", "Summary", "Stock Mentions"]


def test_export_workbook_summary_sheet_has_expected_row(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="x", text_en="x", start_ts=None, end_ts=None)
        store.add_summary_bullet("market opened flat", [0, 1])

        target = tmp_path / "notes.xlsx"
        excel_exporter.export_workbook(store, target)

        sheet = openpyxl.load_workbook(target)["Summary"]
        assert [c.value for c in sheet[1]] == excel_exporter.SUMMARY_COLUMNS
        assert sheet[2][1].value == "market opened flat"
        assert sheet[2][2].value == "0, 1"


def test_export_workbook_stock_mentions_sheet_resolves_speaker_label(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="x", text_en="x", start_ts=None, end_ts=None)
        store.rename_speaker(1, "Anchor")
        store.add_stock_mention(company="Reliance Industries", speaker_id=1, segment_id=0, quote="x", source="dictionary")

        target = tmp_path / "notes.xlsx"
        excel_exporter.export_workbook(store, target)

        sheet = openpyxl.load_workbook(target)["Stock Mentions"]
        assert [c.value for c in sheet[1]] == excel_exporter.STOCK_MENTION_COLUMNS
        assert sheet[2][1].value == "Reliance Industries"
        assert sheet[2][2].value == "Anchor"
        assert sheet[2][5].value == "dictionary"
