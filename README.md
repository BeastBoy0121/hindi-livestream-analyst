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
rationale and phase breakdown. Status: **Phase 0 — environment validation**.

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

### Phase 0: WhisperLiveKit (inside WSL2)

```bash
wsl -d Ubuntu
python3 -m venv ~/wlk-venv && source ~/wlk-venv/bin/activate
pip install "whisperlivekit[diarization-sortformer]" --extra-index-url <cu129 wheel index, see WhisperLiveKit docs>
wlk --model medium --language hi --target-language en --diarization
```

Smoke-test with a short local Hindi audio clip before pointing this at a
live stream — see the plan's Phase 0 verification steps.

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
- Overlapping/simultaneous speech is flagged as low-confidence, not split into
  separate speakers — that needs a source-separation model, out of scope here.
- Translation/summary "verification" (Phase 4) flags likely issues for human
  review; it does not guarantee correctness.
