"""WebSocket client for a self-hosted WhisperLiveKit server's /asr endpoint.

Per docs/API.md, the server resends its *entire* `lines` list on every
update message (in "full" mode), each entry carrying `speaker`, `text`,
`start`, `end`, and optional `translation`. A line's index in that list is
used here as its stable `seq` key.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from urllib.parse import urlencode

import websockets

from livestream_analyst.config import WhisperLiveKitConfig

logger = logging.getLogger(__name__)


@dataclass
class TranscriptLine:
    seq: int
    speaker: int | None
    text: str
    start: str | None
    end: str | None
    translation: str | None
    speaker_confidence: float | None = None


def parse_lines(lines_payload: list[dict]) -> list[TranscriptLine]:
    """Convert WhisperLiveKit's `lines` payload into TranscriptLines.

    `text`/`translation` can be JSON null (not merely absent) for an
    in-progress line, e.g. before any words have been decoded yet - `.get(key)
    or default` is used rather than `.get(key, default)`, which only applies
    the default when the key is missing.

    `speaker_confidence` is only present against a WhisperLiveKit install with
    this project's patches applied (see scripts/apply_wlk_patches.py) - it
    reads as `None` against an unpatched server.
    """
    return [
        TranscriptLine(
            seq=i,
            speaker=line.get("speaker"),
            text=line.get("text") or "",
            start=line.get("start"),
            end=line.get("end"),
            translation=line.get("translation"),
            speaker_confidence=line.get("speaker_confidence"),
        )
        for i, line in enumerate(lines_payload)
    ]


class WhisperLiveKitClient:
    def __init__(self, config: WhisperLiveKitConfig) -> None:
        self.config = config

    def _connect_url(self) -> str:
        params = {"language": self.config.language}
        if self.config.target_language:
            params["target_language"] = self.config.target_language
        return f"{self.config.ws_url}?{urlencode(params)}"

    async def stream(
        self, pcm_chunks: AsyncIterator[bytes]
    ) -> AsyncIterator[list[TranscriptLine]]:
        """Send PCM audio, yield the updated transcript lines after each server message.

        `ping_interval=None` disables the client's own liveness ping: this is a
        local connection where GPU inference can block the server's event loop
        for well over the default 20s ping timeout, which was otherwise killing
        the connection mid-transcription even though the server was still alive
        and making progress.
        """
        async with websockets.connect(
            self._connect_url(), max_size=None, ping_interval=None
        ) as ws:

            async def _sender() -> None:
                async for chunk in pcm_chunks:
                    await ws.send(chunk)
                await ws.send(b"")  # signal end-of-audio per API.md

            sender_task = asyncio.create_task(_sender())

            try:
                async for raw_message in ws:
                    if isinstance(raw_message, bytes):
                        continue
                    message = json.loads(raw_message)
                    lines = message.get("lines")
                    if not lines:
                        continue
                    yield parse_lines(lines)
            finally:
                sender_task.cancel()
