import asyncio

import pytest

from livestream_analyst.capture.stream_resolver import ResolvedStream
from livestream_analyst.config import AppConfig, StreamConfig
from livestream_analyst.orchestrator import pipeline_worker


def _config() -> AppConfig:
    return AppConfig(stream=StreamConfig(url="https://example.com/watch"))


class _StopLoop(BaseException):
    """Used to end run_pipeline's infinite loop in tests; a BaseException so
    it isn't swallowed by run_pipeline's own `except Exception` resilience
    handling, same as asyncio.CancelledError isn't."""


async def _fast_sleep(_seconds: float) -> None:
    return None


async def _drive(monkeypatch, resolved: ResolvedStream, n_cycles: int, seconds_per_cycle: float) -> list[float]:
    """Run pipeline_worker.run_pipeline for n_cycles reconnects, recording
    the start_offset_seconds passed to _run_once on each one, then stop it."""
    offsets_seen: list[float] = []
    clock = {"t": 0.0}

    async def fake_run_once(config, store, audio_url, start_offset_seconds):
        offsets_seen.append(start_offset_seconds)
        clock["t"] += seconds_per_cycle
        if len(offsets_seen) >= n_cycles:
            raise _StopLoop()
        raise pipeline_worker.StreamStalledError("simulated disconnect")

    monkeypatch.setattr(pipeline_worker.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(pipeline_worker, "resolve_live_audio_url", lambda url: resolved)
    monkeypatch.setattr(pipeline_worker, "_run_once", fake_run_once)
    monkeypatch.setattr(pipeline_worker.asyncio, "sleep", _fast_sleep)

    with pytest.raises(_StopLoop):
        await pipeline_worker.run_pipeline(_config(), store=None)

    return offsets_seen


def test_vod_reconnect_seeks_forward_instead_of_restarting(monkeypatch):
    resolved = ResolvedStream(url="https://example.com/audio", is_live=False)

    offsets = asyncio.run(_drive(monkeypatch, resolved, n_cycles=3, seconds_per_cycle=10.0))

    assert offsets == [0.0, 10.0, 20.0]


def test_live_reconnect_never_seeks(monkeypatch):
    resolved = ResolvedStream(url="https://example.com/audio", is_live=True)

    offsets = asyncio.run(_drive(monkeypatch, resolved, n_cycles=3, seconds_per_cycle=10.0))

    assert offsets == [0.0, 0.0, 0.0]
