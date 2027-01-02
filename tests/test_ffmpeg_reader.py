import asyncio

from livestream_analyst.capture.ffmpeg_reader import FfmpegAudioReader


class _FakeStream:
    async def read(self, n):
        return b""


class _FakeProcess:
    def __init__(self):
        self.returncode = None
        self.stdout = _FakeStream()
        self.stderr = _FakeStream()

    def terminate(self):
        self.returncode = 0

    async def wait(self):
        return 0


def _capture_exec_args(monkeypatch):
    captured = {}

    async def fake_create_subprocess_exec(*args, **kwargs):
        captured["args"] = args
        return _FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
    return captured


def test_no_seek_flag_when_offset_is_zero(monkeypatch):
    captured = _capture_exec_args(monkeypatch)

    async def run():
        async with FfmpegAudioReader("https://example.com/audio", start_offset_seconds=0.0):
            pass

    asyncio.run(run())

    assert "-ss" not in captured["args"]


def test_seek_flag_included_when_offset_is_positive(monkeypatch):
    captured = _capture_exec_args(monkeypatch)

    async def run():
        async with FfmpegAudioReader("https://example.com/audio", start_offset_seconds=42.5):
            pass

    asyncio.run(run())

    args = captured["args"]
    assert "-ss" in args
    assert args[args.index("-ss") + 1] == "42.5"
    # seek must come before -i so ffmpeg does the (fast) input seek, not an
    # output seek that would still decode/discard everything before it
    assert args.index("-ss") < args.index("-i")
