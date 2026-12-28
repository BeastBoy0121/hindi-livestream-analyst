"""Apply this project's hand-maintained patches to a WhisperLiveKit + nllw venv.

These patches are required for the pipeline to run correctly on a 4GB-VRAM
GPU (see README "Known limitations") - without them the server OOMs at
startup or the connection dies mid-transcription. They used to be prose
"edit this line in your venv" instructions; this script replaces that with
one command to re-run after any reinstall/upgrade of those two packages.

Each patch is an idempotent exact-text search-and-replace rather than a
classic unified diff: there's no pristine upstream copy to diff against with
stable line numbers, and a text search is inherently safe to re-run - it
skips cleanly if already applied, and fails loudly (rather than silently
mis-patching) if the target text has changed upstream.

Run with the venv's own Python (the one `wlk` is installed into), e.g.:
    source ~/wlk-venv/bin/activate && python3 scripts/apply_wlk_patches.py
"""

import importlib
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Patch:
    name: str
    package: str  # importable package name, used to locate the install dir
    relative_path: str  # file path within that package's directory
    old: str
    new: str
    description: str


PATCHES = [
    Patch(
        name="0001-force-nllb-translation-onto-cpu",
        package="nllw",
        relative_path="core.py",
        old='device = "cuda" if torch.cuda.is_available() else "cpu"',
        new='device = "cpu"  # patched: keep NLLB off GPU to leave VRAM for ASR+diarization',
        description=(
            "Keeps NLLB translation off the GPU entirely so Whisper + Sortformer "
            "diarization have the 4GB VRAM budget to themselves; CTranslate2 is "
            "fast enough on CPU for this model size. Matches both occurrences of "
            "this line (the module-level loader and TranslationBackend.__init__)."
        ),
    ),
    Patch(
        name="0002-disable-server-websocket-keepalive",
        package="whisperlivekit",
        relative_path="basic_server.py",
        old='        "lifespan": "on",\n    }',
        new=(
            '        "lifespan": "on",\n'
            '        "ws_ping_interval": None,\n'
            '        "ws_ping_timeout": None,\n'
            "    }"
        ),
        description=(
            "Disables uvicorn's own websocket keepalive ping. GPU-bound inference "
            "can block the server's event loop past the default 20s ping timeout, "
            "which otherwise kills the connection mid-transcription even though "
            "the server is still alive and making progress - safe to disable for "
            "a local connection where real data flow already proves liveness."
        ),
    ),
]


def _package_dir(package: str) -> Path:
    module = importlib.import_module(package)
    return Path(module.__file__).parent


def apply_patch(patch: Patch) -> str:
    target = _package_dir(patch.package) / patch.relative_path
    content = target.read_text(encoding="utf-8")

    if patch.old not in content:
        if patch.new in content:
            return f"[skip] {patch.name}: already applied"
        return f"[FAIL] {patch.name}: expected text not found in {target} (package may have changed upstream)"

    count = content.count(patch.old)
    target.write_text(content.replace(patch.old, patch.new), encoding="utf-8")
    return f"[ok]   {patch.name}: patched {target} ({count} occurrence(s))"


def main() -> int:
    results = [apply_patch(patch) for patch in PATCHES]
    print("\n".join(results))
    return 1 if any(line.startswith("[FAIL]") for line in results) else 0


if __name__ == "__main__":
    sys.exit(main())
