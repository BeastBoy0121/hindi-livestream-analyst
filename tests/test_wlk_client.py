from livestream_analyst.capture.wlk_client import WhisperLiveKitClient, parse_lines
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


def test_parse_lines_handles_json_null_text_and_translation():
    # WhisperLiveKit sends `"text": null` (key present, value null) for an
    # in-progress line - this must not crash or produce text=None.
    lines = parse_lines([{"speaker": 1, "text": None, "start": "0:00:00", "end": None, "translation": None}])

    assert lines[0].text == ""
    assert lines[0].translation is None
    assert lines[0].speaker == 1


def test_parse_lines_uses_index_as_seq():
    lines = parse_lines([{"text": "one"}, {"text": "two"}])

    assert [line.seq for line in lines] == [0, 1]
