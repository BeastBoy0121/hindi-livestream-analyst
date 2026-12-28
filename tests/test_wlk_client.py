from livestream_analyst.capture.wlk_client import WhisperLiveKitClient
from livestream_analyst.config import WhisperLiveKitConfig


def test_connect_url_includes_language_and_target():
    client = WhisperLiveKitClient(
        WhisperLiveKitConfig(host="localhost", port=8000, language="hi", target_language="en")
    )
    url = client._connect_url()
    assert url.startswith("ws://localhost:8000/asr?")
    assert "language=hi" in url
    assert "target_language=en" in url


def test_connect_url_omits_target_when_unset():
    client = WhisperLiveKitClient(
        WhisperLiveKitConfig(host="localhost", port=8000, language="hi", target_language="")
    )
    url = client._connect_url()
    assert "target_language" not in url
