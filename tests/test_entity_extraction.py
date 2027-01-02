import asyncio
from pathlib import Path

from livestream_analyst.config import AppConfig, StreamConfig, SummarizationConfig
from livestream_analyst.orchestrator.state_store import StateStore
from livestream_analyst.summarization import entity_extraction, llm_client


def _config(enabled: bool) -> AppConfig:
    return AppConfig(
        stream=StreamConfig(url="https://example.com"),
        summarization=SummarizationConfig(enabled=enabled, interval_seconds=45),
    )


def _store_with_segments(tmp_path: Path) -> StateStore:
    store = StateStore(tmp_path / "test.db")
    store.upsert_segment(0, speaker=1, text_hi="आज रिलायंस के शेयर मे बहुत तेजी देखी गई है", text_en="Reliance shares rose a lot today", start_ts=None, end_ts=None)
    store.upsert_segment(1, speaker=2, text_hi="हाँ बिल्कुल सही कहा आपने इस बारे मे", text_en="yes you're absolutely right about that", start_ts=None, end_ts=None)
    return store


def test_dictionary_pass_runs_regardless_of_enabled(tmp_path: Path):
    store = _store_with_segments(tmp_path)

    asyncio.run(entity_extraction._run_once(_config(enabled=False), store))

    mentions = store.recent_stock_mentions()
    assert len(mentions) == 1
    assert mentions[0]["company"] == "Reliance Industries"
    assert mentions[0]["source"] == "dictionary"


def test_llm_path_skipped_when_disabled(tmp_path: Path, monkeypatch):
    store = _store_with_segments(tmp_path)
    called = False

    def _fail_if_called(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("summarize should not be called when disabled")

    monkeypatch.setattr(llm_client, "summarize", _fail_if_called)

    asyncio.run(entity_extraction._run_once(_config(enabled=False), store))

    assert not called
    assert store.recent_summary_bullets() == []


def test_llm_path_persists_filtered_output_when_enabled(tmp_path: Path, monkeypatch):
    store = _store_with_segments(tmp_path)

    fake_result = llm_client.SummaryResult(
        bullets=[llm_client.SummaryBulletOut(text="market discussion", segment_ids=[0, 1])],
        stock_mentions=[
            llm_client.StockMentionOut(company="Reliance Industries", speaker_id=1, segment_id=0, quote="x"),
        ],
    )
    monkeypatch.setattr(llm_client, "summarize", lambda config, segments: fake_result)

    asyncio.run(entity_extraction._run_once(_config(enabled=True), store))

    bullets = store.recent_summary_bullets()
    assert len(bullets) == 1
    assert bullets[0]["text"] == "market discussion"

    mentions = store.recent_stock_mentions()
    sources = {m["source"] for m in mentions}
    assert "dictionary" in sources
    assert "llm" in sources


def test_llm_path_drops_hallucinated_citations_before_persisting(tmp_path: Path, monkeypatch):
    store = _store_with_segments(tmp_path)

    fake_result = llm_client.SummaryResult(
        bullets=[llm_client.SummaryBulletOut(text="hallucinated", segment_ids=[999])],
        stock_mentions=[],
    )
    monkeypatch.setattr(llm_client, "summarize", lambda config, segments: fake_result)

    asyncio.run(entity_extraction._run_once(_config(enabled=True), store))

    assert store.recent_summary_bullets() == []


def test_cursor_advances_to_max_processed_seq(tmp_path: Path):
    store = _store_with_segments(tmp_path)

    asyncio.run(entity_extraction._run_once(_config(enabled=False), store))

    assert store.get_cursor(entity_extraction.CURSOR_NAME) == 1


def test_second_cycle_only_processes_new_segments(tmp_path: Path):
    store = _store_with_segments(tmp_path)
    asyncio.run(entity_extraction._run_once(_config(enabled=False), store))

    store.upsert_segment(2, speaker=1, text_hi="टीसीएस मे तेजी", text_en="TCS rallied", start_ts=None, end_ts=None)
    asyncio.run(entity_extraction._run_once(_config(enabled=False), store))

    mentions = store.recent_stock_mentions()
    companies = {m["company"] for m in mentions}
    assert companies == {"Reliance Industries", "Tata Consultancy Services"}
    assert store.get_cursor(entity_extraction.CURSOR_NAME) == 2
