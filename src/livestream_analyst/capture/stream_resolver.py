"""Resolve a YouTube live broadcast to a direct audio stream URL via yt-dlp.

Live manifest URLs expire/rotate, so callers should re-resolve periodically
(see AppConfig.stream.reresolve_seconds) rather than resolving once.
"""

import logging

import yt_dlp

logger = logging.getLogger(__name__)


class StreamResolutionError(RuntimeError):
    pass


def resolve_live_audio_url(youtube_url: str) -> str:
    """Return a direct audio URL (ffmpeg-readable) for a live YouTube broadcast."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "format": "bestaudio/best",
        "noplaylist": True,
        # Without a JS runtime, yt-dlp can't solve YouTube's "n" challenge and
        # the resolved URL gets rejected with a 403 from googlevideo.com.
        "js_runtimes": {"node": {}},
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(youtube_url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise StreamResolutionError(f"could not resolve stream for {youtube_url}: {exc}") from exc

    url = info.get("url")
    if not url:
        raise StreamResolutionError(f"yt-dlp returned no stream url for {youtube_url}")

    logger.info("resolved live audio url (is_live=%s)", info.get("is_live"))
    return url
