"""Periodic pass over newly-arrived transcript: dictionary stock-mention
tagging (always on) plus optional LLM summarization/extraction.

Mirrors the resilience pattern of orchestrator.pipeline_worker.run_pipeline:
everything except cancellation is logged and retried, so a bad LLM response
or a transient Ollama outage never takes down the rest of the app.
"""

import asyncio
import logging

from livestream_analyst.config import AppConfig
from livestream_analyst.orchestrator.state_store import StateStore
from livestream_analyst.summarization import llm_client, stock_dictionary

logger = logging.getLogger(__name__)

CURSOR_NAME = "entity_extraction"
MIN_NEW_CHARS_FOR_LLM = 40


async def run_entity_extraction_loop(config: AppConfig, store: StateStore) -> None:
    while True:
        await asyncio.sleep(config.summarization.interval_seconds)
        try:
            await _run_once(config, store)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("unexpected entity-extraction error; will retry next cycle")


async def _run_once(config: AppConfig, store: StateStore) -> None:
    last_seq = store.get_cursor(CURSOR_NAME)
    new_segments = store.recent_segments(since_seq=last_seq)
    if not new_segments:
        return

    speakable_segments = [seg for seg in new_segments if seg.get("speaker") != -2]

    for seg in speakable_segments:
        text = " ".join(filter(None, [seg.get("text_hi"), seg.get("text_en")]))
        for company, _alias in stock_dictionary.find_mentions(text):
            store.add_stock_mention(
                company=company,
                speaker_id=seg.get("speaker"),
                segment_id=seg["seq"],
                quote=seg.get("text_hi") or seg.get("text_en"),
                source="dictionary",
            )

    if config.summarization.enabled and speakable_segments:
        new_text_len = sum(len(seg.get("text_hi") or "") for seg in speakable_segments)
        if new_text_len >= MIN_NEW_CHARS_FOR_LLM:
            result = await asyncio.to_thread(llm_client.summarize, config.summarization, speakable_segments)
            if result is not None:
                valid_seqs = {seg["seq"] for seg in speakable_segments}
                result = llm_client.filter_valid_citations(result, valid_seqs)
                for bullet in result.bullets:
                    store.add_summary_bullet(bullet.text, bullet.segment_ids)
                for mention in result.stock_mentions:
                    store.add_stock_mention(
                        company=mention.company,
                        speaker_id=mention.speaker_id,
                        segment_id=mention.segment_id,
                        quote=mention.quote,
                        source="llm",
                    )

    store.set_cursor(CURSOR_NAME, new_segments[-1]["seq"])
