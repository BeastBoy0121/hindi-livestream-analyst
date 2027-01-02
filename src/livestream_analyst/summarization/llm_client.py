"""Periodic local summarization via Ollama, with enforced citations.

Calls a small local instruct model (see config.SummarizationConfig) on a
batch of newly-arrived transcript segments, not per utterance, to keep GPU
load manageable and avoid any per-call API cost. `keep_alive=0` releases
VRAM between calls since the model shares the GPU with WhisperLiveKit,
which runs continuously.

Citations (`segment_ids`/`segment_id`) are checked against the actual window
of segments sent to the model - see `filter_valid_citations`. This is a
cheap sanity check against hallucinated line numbers, not a semantic
grounding check (that's Phase 4's job).
"""

import json
import logging
from typing import Any

from pydantic import BaseModel, ValidationError

from livestream_analyst.config import SummarizationConfig

try:
    import ollama
except ImportError:  # optional extra; only required when summarization.enabled
    ollama = None

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are analyzing a live Hindi stock-market/news broadcast. \
You will be given recently-transcribed lines, each tagged with a segment id \
(seq) and a speaker id. Produce a short JSON summary of ONLY this new material.

Rules:
- Every bullet must cite the segment_ids (seq values) it is based on.
- Every stock/company mention must cite exactly one segment_id and include a \
short direct quote from that segment's text.
- Do not invent segment ids that are not in the input.
- Respond with ONLY a JSON object matching this schema, no other text:
{"bullets": [{"text": "...", "segment_ids": [1, 2]}], \
"stock_mentions": [{"company": "...", "speaker_id": 1, "segment_id": 2, "quote": "..."}]}
"""
# Note: deliberately no "if nothing noteworthy, return empty" escape hatch -
# qwen2.5:3b-instruct took that as license to return {} far too often, even
# on transcript windows with clear, explicit stock mentions (confirmed via
# manual A/B testing). filter_valid_citations() and entity_extraction's
# MIN_NEW_CHARS_FOR_LLM gate are the actual guards against noise cycles.


class SummaryBulletOut(BaseModel):
    text: str
    segment_ids: list[int]


class StockMentionOut(BaseModel):
    company: str
    speaker_id: int | None = None
    segment_id: int
    quote: str | None = None


class SummaryResult(BaseModel):
    bullets: list[SummaryBulletOut] = []
    stock_mentions: list[StockMentionOut] = []


def build_prompt(segments: list[dict[str, Any]]) -> str:
    lines = []
    for seg in segments:
        text = seg.get("text_en") or seg.get("text_hi") or ""
        lines.append(f"[seq={seg.get('seq')} speaker={seg.get('speaker')}] {text}")
    return SYSTEM_PROMPT + "\n\nTranscript:\n" + "\n".join(lines)


def summarize(config: SummarizationConfig, segments: list[dict[str, Any]]) -> SummaryResult | None:
    """Call Ollama on this batch of segments. Returns None on any failure
    (connection error, timeout, malformed/invalid JSON) rather than raising -
    callers should treat a skipped cycle as normal, not exceptional."""
    if ollama is None:
        logger.warning("ollama package not installed; skipping summarization cycle")
        return None

    prompt = build_prompt(segments)
    try:
        client = ollama.Client(host=config.ollama_host)
        response = client.generate(
            model=config.model,
            prompt=prompt,
            format="json",
            keep_alive=0,
            options={"temperature": 0.1},
        )
    except Exception:
        logger.warning("ollama generate call failed", exc_info=True)
        return None

    try:
        data = json.loads(response["response"])
        return SummaryResult.model_validate(data)
    except (json.JSONDecodeError, ValidationError, KeyError):
        logger.warning("ollama returned invalid/unparseable JSON, skipping cycle")
        return None


def filter_valid_citations(result: SummaryResult, valid_seqs: set[int]) -> SummaryResult:
    """Drop any citation that doesn't resolve to a seq in valid_seqs.

    A bullet with zero remaining valid segment_ids, or a stock mention whose
    single segment_id doesn't resolve, is dropped entirely rather than kept
    ungrounded.
    """
    bullets = []
    for bullet in result.bullets:
        kept_ids = [sid for sid in bullet.segment_ids if sid in valid_seqs]
        if kept_ids:
            bullets.append(SummaryBulletOut(text=bullet.text, segment_ids=kept_ids))

    mentions = [m for m in result.stock_mentions if m.segment_id in valid_seqs]

    return SummaryResult(bullets=bullets, stock_mentions=mentions)
