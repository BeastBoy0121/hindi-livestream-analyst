from pathlib import Path

from livestream_analyst.orchestrator.state_store import StateStore


def test_upsert_and_recent_segments(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="नमस्ते", text_en="hello", start_ts="0:00:00", end_ts="0:00:02")
        store.upsert_segment(1, speaker=2, text_hi="कैसे हो", text_en="how are you", start_ts="0:00:02", end_ts="0:00:04")

        all_segments = store.all_segments()
        assert [s["seq"] for s in all_segments] == [0, 1]
        assert all_segments[0]["text_en"] == "hello"

        recent = store.recent_segments(since_seq=0)
        assert [s["seq"] for s in recent] == [1]


def test_upsert_overwrites_same_seq(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="partial", text_en=None, start_ts="0:00:00", end_ts="0:00:01")
        store.upsert_segment(0, speaker=1, text_hi="partial text finished", text_en="done", start_ts="0:00:00", end_ts="0:00:03")

        segments = store.all_segments()
        assert len(segments) == 1
        assert segments[0]["text_hi"] == "partial text finished"
        assert segments[0]["text_en"] == "done"
