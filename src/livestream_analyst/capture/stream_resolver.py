"""Resolve a YouTube live broadcast to a direct audio stream URL via yt-dlp.

Live manifest URLs expire/rotate, so callers should re-resolve periodically
(see AppConfig.stream.reresolve_seconds) rather than resolving once.
"""

import logging
from dataclasses import dataclass

import yt_dlp

logger = logging.getLogger(__name__)


class StreamResolutionError(RuntimeError):
    pass


@dataclass
class ResolvedStream:
    url: str
    is_live: bool


def resolve_live_audio_url(youtube_url: str) -> ResolvedStream:
    """Return a direct audio URL (ffmpeg-readable) for a YouTube broadcast.

    `is_live` tells the caller whether re-resolving naturally lands at the
    current live edge (true live broadcasts) or always returns the same VOD
    from its start (a past broadcast/recording) - callers need this to know
    whether seeking forward on reconnect makes sense at all.
    """
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "format": "bestaudio/best",
        "noplaylist": True,
        # Without a JS runtime, yt-dlp can't solve YouTube's "n" challenge and
        # the resolved URL gets rejected with a 403 from googlevideo.com.
        "js_runtimes": {"node": {}},
        # As of YouTube's current SABR-only rollout, the default client
        # priority (tv/web) either 403s outright or returns SABR-only formats
        # with no plain playable URL. web_embedded still returns an HLS
        # manifest ffmpeg can read directly, but needs a proof-of-origin
        # token to avoid the 403 - see bgutil-ytdlp-pot-provider (run as the
        # `bgutil-provider` Docker container on localhost:4416; the
        # bgutil-ytdlp-pot-provider pip package's yt-dlp plugin talks to it
        # automatically, no further config needed here).
        "extractor_args": {"youtube": {"player_client": ["web_embedded"]}},
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(youtube_url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise StreamResolutionError(f"could not resolve stream for {youtube_url}: {exc}") from exc

    url = info.get("url")
    if not url:
        raise StreamResolutionError(f"yt-dlp returned no stream url for {youtube_url}")

    is_live = bool(info.get("is_live"))
    logger.info("resolved live audio url (is_live=%s)", is_live)
    return ResolvedStream(url=url, is_live=is_live)
