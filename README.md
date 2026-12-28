# Hindi Live-Stream Analyst

Points at a live Hindi-language YouTube stream (e.g. a stock-market/news
broadcast) and produces, locally and without subtitles:

- a rolling Hindi transcript + English translation, speaker-labelled
- a running summary of what's being discussed
- a tracked table of stock/company mentions, attributed to the speaker who said them
- a confidence signal on the translation and summary, instead of blind trust

All on a local web dashboard, with periodic export to Excel. The default
pipeline runs entirely on local/open-source models — no recurring per-call
API costs.

This is built in phases; see the plan this was scaffolded from for the full
rationale and phase breakdown. Status: **Phase 1 — capture, dashboard, Excel
export** working end-to-end against a test video on a 4GB-VRAM GPU (see
Known limitations below for the required WhisperLiveKit patches and the
current real-time factor).

## Architecture

Audio capture (`yt-dlp` + `ffmpeg`) feeds raw PCM into a self-hosted
[WhisperLiveKit](https://github.com/QuentinFuxa/WhisperLiveKit) instance
(local ASR + diarization + translation, Apache-2.0), whose WebSocket output
this project consumes, stores, and layers analysis on top of:

```
yt-dlp/ffmpeg -> WhisperLiveKit (ASR + diarization + translation)
              -> SQLite
              -> [local LLM summarization + stock tracking]  (Phase 3)
              -> [IndicTrans2 cross-check + NLI grounding]    (Phase 4)
              -> web dashboard + Excel export
```

## Setup

### Prerequisites
- Windows 11 with WSL2 (Ubuntu) already set up, GPU-visible inside WSL2
  (`wsl -d Ubuntu -- nvidia-smi` should show your GPU).
- Python 3.11 or 3.12.
- `ffmpeg` on PATH (Windows side, for capture).
- An NVIDIA GPU — developed against a 4GB VRAM RTX 2050; model sizes in
  `config.yaml` are chosen to fit that budget.

### WhisperLiveKit server (inside WSL2)

```bash
wsl -d Ubuntu
python3 -m venv ~/wlk-venv && source ~/wlk-venv/bin/activate
pip install "whisperlivekit[diarization-sortformer]" nllw
pip install --reinstall torch torchaudio --index-url https://download.pytorch.org/whl/cu126  # match your driver's CUDA major version
wlk --host 0.0.0.0 --port 8000 --model medium --language hi --target-language en \
    --nllb-backend ctranslate2 --diarization --pcm-input
```

**On a 4GB-VRAM card (e.g. RTX 2050), apply these two patches to the venv
first** — without them the server either OOMs at startup or the connection
dies mid-transcription every ~1-2 minutes because GPU-bound inference blocks
the event loop past uvicorn's websocket keepalive deadline, and since
reconnects restart the video from position 0, the pipeline gets stuck
re-transcribing only the first ~30-50 seconds forever:

1. In `<venv>/lib/python3.11/site-packages/nllw/core.py`, change both
   `device = "cuda" if torch.cuda.is_available() else "cpu"` lines to
   `device = "cpu"`. This keeps NLLB translation off the GPU entirely so
   Whisper + Sortformer diarization have the VRAM budget to themselves;
   CTranslate2 is fast enough on CPU for this model size.
2. In `<venv>/lib/python3.11/site-packages/whisperlivekit/basic_server.py`,
   add `"ws_ping_interval": None, "ws_ping_timeout": None` to the
   `uvicorn_kwargs` dict passed to `uvicorn.run(...)`. This disables the
   server's own websocket keepalive ping (safe for a local connection, where
   real data flow already proves liveness).

These are reinstall-fragile (a package upgrade undoes them) — if the pipeline
starts hanging/disconnecting again after touching the venv, re-check both.

Smoke-test with a short local Hindi audio clip before pointing this at a
live stream.

### This project (Windows side)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Copy `config.yaml` and point `stream.url` at a live Hindi YouTube broadcast.

### Later phases
- **Phase 3** (summarization/stock tracking): install [Ollama](https://ollama.com)
  and `ollama pull qwen2.5:3b-instruct`.
- **Phase 4** (verification): free Hugging Face account, accept
  `ai4bharat/indictrans2-indic-en-dist-200M`'s license, set `HF_TOKEN` in `.env`.

## Status / Known limitations

- Windows-native GPU diarization support is undocumented upstream; this
  project runs WhisperLiveKit inside WSL2 instead (validated working — GPU is
  visible inside WSL2 on this machine).
- **Real-time factor on a 4GB GPU is currently ~2.5-3x slower than real
  time** even with the patches above (Whisper-medium + diarization alone
  still pin the GPU near 100% utilization) — the pipeline no longer gets
  stuck, but it falls behind a genuinely live stream rather than keeping
  pace with it. Worth revisiting: a smaller Whisper model, `--sortformer-max-speakers`
  tuned down from the 4-speaker default, or accepting growing lag as a known
  limitation for now.
- Overlapping/simultaneous speech is flagged as low-confidence, not split into
  separate speakers — that needs a source-separation model, out of scope here.
- Translation/summary "verification" (Phase 4) flags likely issues for human
  review; it does not guarantee correctness.
