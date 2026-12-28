from pathlib import Path

from fastapi.testclient import TestClient

from livestream_analyst.orchestrator.state_store import StateStore
from livestream_analyst.web.app import create_app


def _client(tmp_path: Path) -> tuple[TestClient, StateStore]:
    store = StateStore(tmp_path / "test.db")
    store.upsert_segment(0, speaker=1, text_hi="x", text_en=None, start_ts=None, end_ts=None)
    store.upsert_segment(1, speaker=2, text_hi="x", text_en=None, start_ts=None, end_ts=None)
    return TestClient(create_app(store)), store


def test_list_speakers_returns_default_labels(tmp_path: Path):
    client, _ = _client(tmp_path)

    response = client.get("/speakers")

    assert response.status_code == 200
    assert response.json() == {"1": "Speaker 1", "2": "Speaker 2"}


def test_rename_speaker_updates_the_resolved_label(tmp_path: Path):
    client, _ = _client(tmp_path)

    response = client.post("/speakers/1/rename", json={"display_name": "Anchor"})

    assert response.status_code == 200
    assert response.json() == {"1": "Anchor", "2": "Speaker 2"}
    assert client.get("/speakers").json()["1"] == "Anchor"


def test_merge_speaker_collapses_both_ids_to_one_label(tmp_path: Path):
    client, _ = _client(tmp_path)
    client.post("/speakers/1/rename", json={"display_name": "Anchor"})

    response = client.post("/speakers/2/merge", json={"into": 1})

    assert response.status_code == 200
    assert response.json() == {"1": "Anchor", "2": "Anchor"}


def test_merge_speaker_into_self_is_rejected(tmp_path: Path):
    client, _ = _client(tmp_path)

    response = client.post("/speakers/1/merge", json={"into": 1})

    assert response.status_code == 400


def test_merge_speaker_already_merged_is_rejected(tmp_path: Path):
    client, _ = _client(tmp_path)
    client.post("/speakers/2/merge", json={"into": 1})

    response = client.post("/speakers/2/merge", json={"into": 1})

    assert response.status_code == 400
