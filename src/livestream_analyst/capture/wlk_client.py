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
        """Send PCM audio, yield the updated transcript lines after each server message."""
        async with websockets.connect(self._connect_url(), max_size=None) as ws:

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
                    yield [
                        TranscriptLine(
                            seq=i,
                            speaker=line.get("speaker"),
                            text=line.get("text", ""),
                            start=line.get("start"),
                            end=line.get("end"),
                            translation=line.get("translation"),
                        )
                        for i, line in enumerate(lines)
                    ]
            finally:
                sender_task.cancel()
