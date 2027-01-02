"""Decode a (live) audio URL into raw s16le/16kHz/mono PCM via ffmpeg.

WhisperLiveKit's --pcm-input mode expects exactly this format, so no
resampling is needed on its side.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Self

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHUNK_BYTES = 3200  # 100ms of s16le mono audio at 16kHz (16000 * 2 * 0.1)


class StreamStalledError(RuntimeError):
    pass


class FfmpegAudioReader:
    """Spawns ffmpeg and yields raw PCM chunks from its stdout.

    Use as an async context manager; iterate `chunks()` for audio data.
    Raises StreamStalledError if no data arrives within `stall_timeout`.

    Reads at the source's native frame rate (`-re`) rather than as fast as
    ffmpeg can decode: for a genuine live stream this is a no-op (the source
    is already realtime-paced), but for a VOD it's essential - without it,
    audio gets fed to WhisperLiveKit many times faster than its ASR can keep
    up with, so the transcript barely advances no matter how long it runs.

    `start_offset_seconds`, when set, seeks the source before reading -
    callers use this to resume a VOD from where a previous session left off
    on reconnect, instead of restarting from the beginning every time.
    """

    def __init__(self, source_url: str, stall_timeout: float = 15.0, start_offset_seconds: float = 0.0) -> None:
        self.source_url = source_url
        self.stall_timeout = stall_timeout
        self.start_offset_seconds = start_offset_seconds
        self._process: asyncio.subprocess.Process | None = None

    async def __aenter__(self) -> Self:
        seek_args = ["-ss", str(self.start_offset_seconds)] if self.start_offset_seconds > 0 else []
        self._process = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-loglevel", "error",
            *seek_args,
            "-re",  # read input at its native frame rate
            "-i", self.source_url,
            "-f", "s16le",
            "-ar", str(SAMPLE_RATE),
            "-ac", "1",
            "-",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()

    async def chunks(self) -> AsyncIterator[bytes]:
        if self._process is None or self._process.stdout is None:
            raise RuntimeError("FfmpegAudioReader must be used as an async context manager")

        while True:
            try:
                data = await asyncio.wait_for(
                    self._process.stdout.read(CHUNK_BYTES), timeout=self.stall_timeout
                )
            except TimeoutError as exc:
                raise StreamStalledError(
                    f"no audio for {self.stall_timeout}s from {self.source_url}"
                ) from exc

            if not data:
                stderr = b""
                if self._process.stderr is not None:
                    stderr = await self._process.stderr.read()
                logger.warning("ffmpeg exited; stderr: %s", stderr.decode(errors="replace"))
                return

            yield data

    async def stop(self) -> None:
        if self._process is None or self._process.returncode is not None:
            return
        self._process.terminate()
        try:
            await asyncio.wait_for(self._process.wait(), timeout=5)
        except TimeoutError:
            self._process.kill()
            await self._process.wait()
