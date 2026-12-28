"""Main capture loop: resolve the live stream, feed WhisperLiveKit, store results.

Restarts from a fresh stream resolution whenever the audio stalls or the
WhisperLiveKit connection drops - live YouTube manifests expire/rotate, so
this is the expected steady state, not an exceptional path.
"""

import asyncio
import logging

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
    """
    while True:
        try:
            await _run_once(config, store)
        except asyncio.CancelledError:
            raise
        except (StreamStalledError, StreamResolutionError, OSError) as exc:
            logger.warning("pipeline interrupted (%s); retrying in %ss", exc, RETRY_BACKOFF_SECONDS)
        except Exception:
            logger.exception("unexpected pipeline error; retrying in %ss", RETRY_BACKOFF_SECONDS)
        await asyncio.sleep(RETRY_BACKOFF_SECONDS)


async def _run_once(config: AppConfig, store: StateStore) -> None:
    audio_url = resolve_live_audio_url(config.stream.url)
    client = WhisperLiveKitClient(config.whisperlivekit)

    async with FfmpegAudioReader(audio_url, stall_timeout=config.stream.stall_timeout_seconds) as reader:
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
