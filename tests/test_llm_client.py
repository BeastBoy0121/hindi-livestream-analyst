import json

from livestream_analyst.config import SummarizationConfig
from livestream_analyst.summarization import llm_client

CONFIG = SummarizationConfig(enabled=True, ollama_host="http://localhost:11434", model="test-model", interval_seconds=45)

SEGMENTS = [
    {"seq": 1, "speaker": 1, "text_hi": "रिलायंस उपर", "text_en": "Reliance is up"},
    {"seq": 2, "speaker": 2, "text_hi": "हाँ सही कहा", "text_en": "yes that's right"},
]


class _FakeClient:
    def __init__(self, response_text: str | None = None, raise_error: bool = False):
        self._response_text = response_text
        self._raise_error = raise_error

    def generate(self, **kwargs):
        if self._raise_error:
            raise ConnectionError("ollama unreachable")
        return {"response": self._response_text}


class _FakeOllamaModule:
    """Stands in for the real `ollama` module, real or absent, in tests."""

    def __init__(self, client: _FakeClient):
        self._client = client

    def Client(self, host):
        return self._client


def test_summarize_parses_valid_json(monkeypatch):
    valid_payload = json.dumps({
        "bullets": [{"text": "market opened up", "segment_ids": [1]}],
        "stock_mentions": [{"company": "Reliance Industries", "speaker_id": 1, "segment_id": 1, "quote": "रिलायंस उपर"}],
    })
    monkeypatch.setattr(llm_client, "ollama", _FakeOllamaModule(_FakeClient(response_text=valid_payload)))

    result = llm_client.summarize(CONFIG, SEGMENTS)

    assert result is not None
    assert result.bullets[0].text == "market opened up"
    assert result.stock_mentions[0].company == "Reliance Industries"


def test_summarize_returns_none_on_malformed_json(monkeypatch):
    monkeypatch.setattr(llm_client, "ollama", _FakeOllamaModule(_FakeClient(response_text="not json")))

    assert llm_client.summarize(CONFIG, SEGMENTS) is None


def test_summarize_returns_none_on_connection_failure(monkeypatch):
    monkeypatch.setattr(llm_client, "ollama", _FakeOllamaModule(_FakeClient(raise_error=True)))

    assert llm_client.summarize(CONFIG, SEGMENTS) is None


def test_summarize_returns_none_when_ollama_not_installed(monkeypatch):
    monkeypatch.setattr(llm_client, "ollama", None)

    assert llm_client.summarize(CONFIG, SEGMENTS) is None


def test_filter_valid_citations_drops_out_of_window_ids():
    result = llm_client.SummaryResult(
        bullets=[llm_client.SummaryBulletOut(text="bullet", segment_ids=[1, 999])],
        stock_mentions=[],
    )

    filtered = llm_client.filter_valid_citations(result, valid_seqs={1, 2})

    assert filtered.bullets[0].segment_ids == [1]


def test_filter_valid_citations_drops_bullet_with_no_valid_ids():
    result = llm_client.SummaryResult(
        bullets=[llm_client.SummaryBulletOut(text="hallucinated", segment_ids=[999])],
        stock_mentions=[],
    )

    filtered = llm_client.filter_valid_citations(result, valid_seqs={1, 2})

    assert filtered.bullets == []


def test_filter_valid_citations_drops_stock_mention_with_invalid_segment_id():
    result = llm_client.SummaryResult(
        bullets=[],
        stock_mentions=[llm_client.StockMentionOut(company="X", speaker_id=1, segment_id=999, quote="q")],
    )

    filtered = llm_client.filter_valid_citations(result, valid_seqs={1, 2})

    assert filtered.stock_mentions == []
