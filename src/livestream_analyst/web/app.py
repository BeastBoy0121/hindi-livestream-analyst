"""Minimal live dashboard: a static page fed by a Server-Sent-Events stream."""

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from livestream_analyst.orchestrator.state_store import StateStore

STATIC_DIR = Path(__file__).parent / "static"
POLL_SECONDS = 1.0


class RenameSpeakerRequest(BaseModel):
    display_name: str


class MergeSpeakerRequest(BaseModel):
    into: int


def create_app(store: StateStore) -> FastAPI:
    app = FastAPI(title="Hindi Live-Stream Analyst")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/stream")
    async def stream() -> EventSourceResponse:
        async def event_generator():
            last_seq = -1
            while True:
                segments = store.recent_segments(since_seq=last_seq)
                if segments:
                    last_seq = segments[-1]["seq"]
                    yield {"event": "segments", "data": json.dumps(segments)}
                await asyncio.sleep(POLL_SECONDS)

        return EventSourceResponse(event_generator())

    @app.get("/speakers")
    async def list_speakers() -> dict[int, str]:
        return store.resolve_speaker_aliases()

    @app.get("/summary")
    async def list_summary() -> list[dict]:
        return store.recent_summary_bullets()

    @app.get("/stock-mentions")
    async def list_stock_mentions() -> list[dict]:
        return store.recent_stock_mentions()

    @app.post("/speakers/{speaker_id}/rename")
    async def rename_speaker(speaker_id: int, body: RenameSpeakerRequest) -> dict[int, str]:
        store.rename_speaker(speaker_id, body.display_name)
        return store.resolve_speaker_aliases()

    @app.post("/speakers/{speaker_id}/merge")
    async def merge_speaker(speaker_id: int, body: MergeSpeakerRequest) -> dict[int, str]:
        if speaker_id == body.into:
            raise HTTPException(status_code=400, detail="cannot merge a speaker into itself")
        try:
            store.merge_speaker(speaker_id, body.into)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return store.resolve_speaker_aliases()

    return app
