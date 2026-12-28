"""Sanity-check the tools this project depends on. Run before each phase's work.

Usage: python scripts/check_environment.py
"""

import shutil
import subprocess
import sys


def check(name: str, ok: bool, detail: str = "") -> None:
    status = "OK" if ok else "MISSING"
    print(f"[{status}] {name}" + (f" - {detail}" if detail else ""))


def main() -> int:
    all_ok = True

    ffmpeg = shutil.which("ffmpeg")
    check("ffmpeg on PATH", ffmpeg is not None, ffmpeg or "install ffmpeg and add to PATH")
    all_ok &= ffmpeg is not None

    ytdlp = shutil.which("yt-dlp")
    check("yt-dlp on PATH", ytdlp is not None, ytdlp or "pip install yt-dlp")
    all_ok &= ytdlp is not None

    try:
        out = subprocess.run(
            ["wsl", "-d", "Ubuntu", "--", "nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            check=False, capture_output=True, text=True, timeout=15,
        )
        gpu_ok = out.returncode == 0 and out.stdout.strip() != ""
        check("GPU visible inside WSL2", gpu_ok, out.stdout.strip() or out.stderr.strip())
        all_ok &= gpu_ok
    except Exception as exc:  # noqa: BLE001 - this is a diagnostic script
        check("GPU visible inside WSL2", False, str(exc))
        all_ok = False

    try:
        import websockets  # noqa: F401
        check("whisperlivekit reachable", False, "run this after starting `wlk` inside WSL2 - not implemented yet")
    except ImportError:
        check("websockets package", False, "pip install -e .")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
