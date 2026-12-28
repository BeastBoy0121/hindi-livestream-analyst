"""Minimal live dashboard: a static page fed by a Server-Sent-Events stream."""

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from sse_starlette.sse import EventSourceResponse

from livestream_analyst.orchestrator.state_store import StateStore

STATIC_DIR = Path(__file__).parent / "static"
POLL_SECONDS = 1.0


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

    return app
