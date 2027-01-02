"""Main capture loop: resolve the live stream, feed WhisperLiveKit, store results.

Restarts from a fresh stream resolution whenever the audio stalls or the
WhisperLiveKit connection drops - live YouTube manifests expire/rotate, so
this is the expected steady state, not an exceptional path.
"""

import asyncio
import logging
import time

from livestream_analyst.capture.ffmpeg_reader import FfmpegAudioReader, StreamStalledError
from livestream_analyst.capture.stream_resolver import StreamResolutionError, resolve_live_audio_url
from livestream_analyst.capture.wlk_client import WhisperLiveKitClient
from livestream_analyst.config import AppConfig
from livestream_analyst.orchestrator.state_store import StateStore

logger = logging.getLogger(__name__)

RETRY_BACKOFF_SECONDS = 5


async def run_pipeline(config: AppConfig, store: StateStore) -> None:
    """Keep the capture pipeline alive for the life of the process.

    A live feed will hit stream stalls, dropped connections, and occasional
    malformed/unexpected messages from WhisperLiveKit - none of those should
    take down the web dashboard or Excel export running alongside it, so
    everything except cancellation is logged and retried rather than raised.

    For a VOD (is_live=False), a reconnect re-resolves the *same* recording
    from its start every time, so without tracking progress, a slow GPU that
    can't keep up with WhisperLiveKit's transcription backlog (see
    ffmpeg_reader.FfmpegAudioReader's docstring) gets stuck re-transcribing
    only the first minute or so, forever. `offset_seconds` accumulates the
    real wall-clock time spent feeding audio across reconnects and is passed
    back in as a seek position, so each retry picks up roughly where the
    last one left off instead of restarting from zero. This is deliberately
    approximate (it includes a little resolution/connection overhead as if
    it were consumed audio) rather than tracking WhisperLiveKit's own
    per-segment timestamps, whose exact string format isn't contractual.
    A genuine live broadcast has no such fixed position - re-resolving
    already lands at the current live edge - so offset_seconds is reset to
    zero whenever is_live is true, and a reconnect there only loses the gap.
    """
    offset_seconds = 0.0
    while True:
        try:
            resolved = resolve_live_audio_url(config.stream.url)
        except StreamResolutionError as exc:
            logger.warning("pipeline interrupted (%s); retrying in %ss", exc, RETRY_BACKOFF_SECONDS)
            await asyncio.sleep(RETRY_BACKOFF_SECONDS)
            continue

        if resolved.is_live:
            offset_seconds = 0.0

        session_start = time.monotonic()
        try:
            await _run_once(config, store, resolved.url, start_offset_seconds=offset_seconds)
        except asyncio.CancelledError:
            raise
        except (StreamStalledError, OSError) as exc:
            logger.warning("pipeline interrupted (%s); retrying in %ss", exc, RETRY_BACKOFF_SECONDS)
        except Exception:
            logger.exception("unexpected pipeline error; retrying in %ss", RETRY_BACKOFF_SECONDS)
        finally:
            if not resolved.is_live:
                offset_seconds += time.monotonic() - session_start

        await asyncio.sleep(RETRY_BACKOFF_SECONDS)


async def _run_once(config: AppConfig, store: StateStore, audio_url: str, start_offset_seconds: float) -> None:
    client = WhisperLiveKitClient(config.whisperlivekit)

    async with FfmpegAudioReader(
        audio_url,
        stall_timeout=config.stream.stall_timeout_seconds,
        start_offset_seconds=start_offset_seconds,
    ) as reader:
        async for lines in client.stream(reader.chunks()):
            for line in lines:
                store.upsert_segment(
                    seq=line.seq,
                    speaker=line.speaker,
                    text_hi=line.text,
                    text_en=line.translation,
                    start_ts=line.start,
                    end_ts=line.end,
                    speaker_confidence=line.speaker_confidence,
                )
