from pathlib import Path

import pytest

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


def test_upsert_round_trips_speaker_confidence(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(
            0, speaker=1, text_hi="x", text_en="x", start_ts=None, end_ts=None, speaker_confidence=0.42
        )
        assert store.all_segments()[0]["speaker_confidence"] == 0.42


def test_upsert_defaults_speaker_confidence_to_none(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="x", text_en="x", start_ts=None, end_ts=None)
        assert store.all_segments()[0]["speaker_confidence"] is None


def test_resolve_speaker_aliases_defaults_to_speaker_n(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="x", text_en=None, start_ts=None, end_ts=None)
        store.upsert_segment(1, speaker=2, text_hi="x", text_en=None, start_ts=None, end_ts=None)

        assert store.resolve_speaker_aliases() == {1: "Speaker 1", 2: "Speaker 2"}


def test_resolve_speaker_aliases_ignores_silence_markers(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=-2, text_hi="", text_en=None, start_ts=None, end_ts=None)
        store.upsert_segment(1, speaker=1, text_hi="x", text_en=None, start_ts=None, end_ts=None)

        assert store.resolve_speaker_aliases() == {1: "Speaker 1"}


def test_rename_speaker_overrides_default_label(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="x", text_en=None, start_ts=None, end_ts=None)

        store.rename_speaker(1, "Anchor")

        assert store.resolve_speaker_aliases() == {1: "Anchor"}


def test_merge_speaker_resolves_both_ids_to_the_target(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="x", text_en=None, start_ts=None, end_ts=None)
        store.upsert_segment(1, speaker=3, text_hi="x", text_en=None, start_ts=None, end_ts=None)
        store.rename_speaker(1, "Anchor")

        store.merge_speaker(3, into_speaker_id=1)

        assert store.resolve_speaker_aliases() == {1: "Anchor", 3: "Anchor"}


def test_merge_speaker_resolves_transitively_through_a_later_merge(tmp_path: Path):
    """A root that already has followers can itself be merged later - resolution
    must still walk the full chain, even though a single merge only ever
    rewrites one row (see StateStore.merge_speaker's docstring)."""
    with StateStore(tmp_path / "test.db") as store:
        for seq, speaker in enumerate([1, 2, 3]):
            store.upsert_segment(seq, speaker=speaker, text_hi="x", text_en=None, start_ts=None, end_ts=None)

        store.merge_speaker(2, into_speaker_id=1)  # 2 -> 1
        store.merge_speaker(1, into_speaker_id=3)  # 1 -> 3, so 2 is now 2->1->3

        assert store.resolve_speaker_aliases() == {1: "Speaker 3", 2: "Speaker 3", 3: "Speaker 3"}


def test_merge_speaker_rejects_merging_into_its_own_canonical_speaker(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.upsert_segment(0, speaker=1, text_hi="x", text_en=None, start_ts=None, end_ts=None)
        store.upsert_segment(1, speaker=2, text_hi="x", text_en=None, start_ts=None, end_ts=None)
        store.merge_speaker(2, into_speaker_id=1)

        with pytest.raises(ValueError):
            store.merge_speaker(2, into_speaker_id=1)


def test_cursor_defaults_to_negative_one(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        assert store.get_cursor("entity_extraction") == -1


def test_cursor_round_trips_and_can_be_updated(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.set_cursor("entity_extraction", 5)
        assert store.get_cursor("entity_extraction") == 5

        store.set_cursor("entity_extraction", 9)
        assert store.get_cursor("entity_extraction") == 9


def test_summary_bullet_round_trips_segment_ids(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.add_summary_bullet("market opened flat", [1, 2, 3])

        bullets = store.recent_summary_bullets()
        assert len(bullets) == 1
        assert bullets[0]["text"] == "market opened flat"
        assert bullets[0]["segment_ids"] == [1, 2, 3]


def test_recent_summary_bullets_orders_newest_first(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.add_summary_bullet("first", [1])
        store.add_summary_bullet("second", [2])

        bullets = store.recent_summary_bullets()
        assert [b["text"] for b in bullets] == ["second", "first"]


def test_stock_mention_round_trips(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.add_stock_mention(
            company="Reliance Industries",
            speaker_id=1,
            segment_id=4,
            quote="रिलायंस के शेयर",
            source="dictionary",
        )

        mentions = store.recent_stock_mentions()
        assert len(mentions) == 1
        assert mentions[0]["company"] == "Reliance Industries"
        assert mentions[0]["speaker_id"] == 1
        assert mentions[0]["segment_id"] == 4
        assert mentions[0]["source"] == "dictionary"


def test_recent_stock_mentions_orders_newest_first(tmp_path: Path):
    with StateStore(tmp_path / "test.db") as store:
        store.add_stock_mention(company="A", speaker_id=1, segment_id=1, quote=None, source="dictionary")
        store.add_stock_mention(company="B", speaker_id=1, segment_id=2, quote=None, source="llm")

        mentions = store.recent_stock_mentions()
        assert [m["company"] for m in mentions] == ["B", "A"]
