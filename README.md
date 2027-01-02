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
export** working end-to-end against a test video on a 4GB-VRAM GPU; **Phase 2
— speaker labelling quality** in progress (see Known limitations below for the
required WhisperLiveKit patches, the current real-time factor, and the
speaker-confidence heuristic).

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
- Node.js on PATH (Windows side) — yt-dlp needs a JS runtime to solve
  YouTube's challenge and resolve a working audio URL; without it, stream
  resolution intermittently fails with a 403 from googlevideo.com.
- Docker, running the `bgutil-ytdlp-pot-provider` proof-of-origin token
  server (see below) — as of YouTube's current SABR-only rollout, the
  `tv`/`web` clients yt-dlp tries by default either 403 outright or return
  SABR-only formats with no plain playable URL. `player_client=web_embedded`
  (set in `stream_resolver.py`) still returns a plain HLS manifest ffmpeg can
  read directly, but needs a PO token to avoid the 403.
- An NVIDIA GPU — developed against a 4GB VRAM RTX 2050; model sizes in
  `config.yaml` are chosen to fit that budget.

### PO-token provider (for YouTube stream resolution)

```bash
pip install bgutil-ytdlp-pot-provider  # yt-dlp plugin; talks to the server below
docker run --name bgutil-provider -d --init -p 127.0.0.1:4416:4416 brainicism/bgutil-ytdlp-pot-provider
```

yt-dlp's plugin auto-detects the server at `http://127.0.0.1:4416` with no
further config. See [Brainicism/bgutil-ytdlp-pot-provider](https://github.com/Brainicism/bgutil-ytdlp-pot-provider)
for details; the HTTP server keeps itself up to date, no manual rebuilds.

### WhisperLiveKit server (inside WSL2)

```bash
wsl -d Ubuntu
python3 -m venv ~/wlk-venv && source ~/wlk-venv/bin/activate
pip install "whisperlivekit[diarization-sortformer]" nllw
pip install --reinstall torch torchaudio --index-url https://download.pytorch.org/whl/cu126  # match your driver's CUDA major version
wlk --host 0.0.0.0 --port 8000 --model medium --language hi --target-language en \
    --nllb-backend ctranslate2 --diarization --pcm-input
```

**On a 4GB-VRAM card (e.g. RTX 2050), apply this project's WhisperLiveKit
patches to the venv first** — without them the server either OOMs at startup
or the connection dies mid-transcription every ~1-2 minutes because GPU-bound
inference blocks the event loop past uvicorn's websocket keepalive deadline,
and since reconnects restart the video from position 0, the pipeline gets
stuck re-transcribing only the first ~30-50 seconds forever:

```bash
source ~/wlk-venv/bin/activate
python3 scripts/apply_wlk_patches.py
```

See `scripts/apply_wlk_patches.py` for exactly what each patch does and why
(forcing NLLB translation onto CPU to free VRAM; disabling the server's own
websocket keepalive ping). These edit the installed packages directly, so
they're reinstall-fragile (a package upgrade undoes them) — re-run the script
after any `pip install --upgrade`/reinstall of `whisperlivekit` or `nllw`, or
if the pipeline starts hanging/disconnecting again. The script is idempotent
and safe to re-run (skips patches already applied, fails loudly if a
package's code has changed enough that the patch no longer applies cleanly).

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
- **WhisperLiveKit force-closes a session if its transcription backlog
  doesn't clear within 30 seconds** (`PipelineOverloaded` in `processing_queue.py`,
  not something this project's patches touch). Given the real-time factor
  above, a sustained live feed will hit this repeatedly - expect periodic
  disconnects, not just growing lag, under real continuous use. `pipeline_worker.py`'s
  retry loop reconnects automatically, but diarization state (and therefore
  speaker ids) does **not** carry across a reconnect: the same person will
  get a new speaker id afterward. This is exactly the gap the Speakers panel's
  manual merge is for.
- **On a thermally-constrained laptop, check the GPU isn't throttled before
  trusting any of the above figures.** On the RTX 2050 this was developed
  against (a Lenovo IdeaPad), sustained full-load inference triggered the
  laptop's own software thermal slowdown within under a minute, cutting SM
  clock to ~35% (confirm via `nvidia-smi -q -d TEMPERATURE,CLOCK` -
  `clocks_event_reasons.active` nonzero and `GPU Max Operating Temp` far
  below the real `GPU Slowdown Temp`/`Shutdown Temp` means this is happening).
  This made the backlog disconnects above fire almost immediately instead of
  after a minute or so. Raising the OEM power/thermal profile (e.g. Lenovo
  Vantage's performance mode) raised `GPU Max Operating Temp` from 65°C to
  87°C and fixed it - check for an equivalent setting on your own machine
  before concluding the GPU itself is too weak for this workload.
- Overlapping/simultaneous speech is flagged as low-confidence, not split into
  separate speakers — that needs a source-separation model, out of scope here.
- Translation/summary "verification" (Phase 4) flags likely issues for human
  review; it does not guarantee correctness.
- **Speaker confidence is a heuristic, not a true model confidence.** It's the
  ratio of the winning speaker's diarization-overlap duration to the sum of
  that and the runner-up speaker's overlap for the same span
  (`winner / (winner + runner_up)`, 1.0 when no runner-up overlaps at all) —
  see patches 0003-0009 in `scripts/apply_wlk_patches.py`. Rows below 0.65 are
  flagged `Low Confidence?` in Excel and shown with a ⚠ in the dashboard
  (`AMBIGUOUS_THRESHOLD` in `web/static/index.html`); both thresholds are kept
  in sync by eye, not by shared config. Only present at all when this
  project's patches are applied — an unpatched WhisperLiveKit server simply
  omits the field, and we fall back to `None`/raw speaker ids.
- The dashboard's **Speakers panel** lets you rename a speaker id to a human
  label, or merge one speaker id into another (for diarization ID drift) via
  `GET/POST /speakers*`. This is a manual safety net, not automatic drift
  correction, and resolution happens in a separate `speaker_aliases` table —
  renaming/merging doesn't rewrite stored segments, so the raw ids in
  `/stream` are unchanged and the dashboard/Excel export resolve labels at
  read time.
- **Verified against real multi-speaker content** (sampled across an ~102-minute
  test recording). An initial 11-point scan at short, scattered timestamps
  only ever caught two speakers overlapping at once, but a targeted
  180-second window known to contain a denser panel discussion
  (1:03:00-1:06:00) showed diarization correctly distinguishing **four**
  distinct speaker ids within a single session. The confidence heuristic
  behaved as intended throughout both tests - it stayed at 1.0 for clean
  single-speaker speech and clear speaker handoffs, and dropped (0.50-0.87
  across the two tests) specifically during genuine overlapping/crosstalk
  speech, correlating with visibly more garbled ASR text at the lowest
  scores. Speaker-ID stability *across* a reconnect was not (and, per the
  point above, cannot be) verified this way - only stability within one
  continuous session.
