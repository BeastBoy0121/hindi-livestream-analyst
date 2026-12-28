from pathlib import Path

from livestream_analyst.config import load_config

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_load_example_config():
    config = load_config(REPO_ROOT / "config.yaml")

    assert config.whisperlivekit.language == "hi"
    assert config.whisperlivekit.target_language == "en"
    assert config.whisperlivekit.ws_url == "ws://localhost:8000/asr"
    assert config.export.excel_path.endswith(".xlsx")
