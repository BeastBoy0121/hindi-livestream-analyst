import pytest
import yt_dlp

from livestream_analyst.capture import stream_resolver


class _FakeYoutubeDL:
    def __init__(self, info):
        self._info = info

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def extract_info(self, url, download):
        return self._info


def _patch_ydl(monkeypatch, info):
    monkeypatch.setattr(stream_resolver.yt_dlp, "YoutubeDL", lambda opts: _FakeYoutubeDL(info))


def test_returns_url_and_is_live_true_for_live_broadcast(monkeypatch):
    _patch_ydl(monkeypatch, {"url": "https://example.com/live.m3u8", "is_live": True})

    resolved = stream_resolver.resolve_live_audio_url("https://www.youtube.com/watch?v=x")

    assert resolved.url == "https://example.com/live.m3u8"
    assert resolved.is_live is True


def test_returns_is_live_false_for_vod(monkeypatch):
    _patch_ydl(monkeypatch, {"url": "https://example.com/vod.m3u8", "is_live": False})

    resolved = stream_resolver.resolve_live_audio_url("https://www.youtube.com/watch?v=x")

    assert resolved.is_live is False


def test_missing_is_live_key_defaults_to_false(monkeypatch):
    _patch_ydl(monkeypatch, {"url": "https://example.com/vod.m3u8"})

    resolved = stream_resolver.resolve_live_audio_url("https://www.youtube.com/watch?v=x")

    assert resolved.is_live is False


def test_missing_url_raises_stream_resolution_error(monkeypatch):
    _patch_ydl(monkeypatch, {"is_live": False})

    with pytest.raises(stream_resolver.StreamResolutionError):
        stream_resolver.resolve_live_audio_url("https://www.youtube.com/watch?v=x")


def test_download_error_raises_stream_resolution_error(monkeypatch):
    class _RaisingYoutubeDL(_FakeYoutubeDL):
        def extract_info(self, url, download):
            raise yt_dlp.utils.DownloadError("boom")

    monkeypatch.setattr(stream_resolver.yt_dlp, "YoutubeDL", lambda opts: _RaisingYoutubeDL({}))

    with pytest.raises(stream_resolver.StreamResolutionError):
        stream_resolver.resolve_live_audio_url("https://www.youtube.com/watch?v=x")
