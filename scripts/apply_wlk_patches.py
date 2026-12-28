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
    Patch(
        name="0003-speaker-confidence-span-resolution",
        package="whisperlivekit",
        relative_path="tokens_alignment.py",
        old='''    def _speaker_for_span(
        self,
        span: Timed,
        diarization_segments: List[SpeakerSegment],
        search_start: int,
    ) -> Tuple[int, int]:
        """Resolve one timed span to a 1-based speaker using the largest overlap.

        ``search_start`` is a forward-only cursor for chronological input. This
        keeps a full refresh linear in the number of spans and speaker spans
        instead of comparing every word with every diarization span.
        """
        span_start = span.start
        span_end = max(span.start, span.end)
        segment_index = search_start

        while (
            segment_index < len(diarization_segments)
            and diarization_segments[segment_index].end <= span_start
        ):
            segment_index += 1

        max_overlap = 0.0
        speaker: Optional[int] = None
        candidate_index = segment_index

        if span_end > span_start:
            while (
                candidate_index < len(diarization_segments)
                and diarization_segments[candidate_index].start < span_end
            ):
                diarization_segment = diarization_segments[candidate_index]
                overlap = self.intersection_duration(span, diarization_segment)
                if overlap > max_overlap:
                    max_overlap = overlap
                    speaker = diarization_segment.speaker + 1
                candidate_index += 1
        elif segment_index < len(diarization_segments):
            diarization_segment = diarization_segments[segment_index]
            if diarization_segment.start <= span_start < diarization_segment.end:
                speaker = diarization_segment.speaker + 1

        # Preserve the previous behavior for an internal diarization gap: text
        # inside covered stream time stays visible under the default speaker.
        return (speaker if speaker is not None else 1), segment_index''',
        new='''    def _speaker_for_span(
        self,
        span: Timed,
        diarization_segments: List[SpeakerSegment],
        search_start: int,
    ) -> Tuple[int, float, int]:
        """Resolve one timed span to a 1-based speaker using the largest overlap.

        ``search_start`` is a forward-only cursor for chronological input. This
        keeps a full refresh linear in the number of spans and speaker spans
        instead of comparing every word with every diarization span.

        Also returns a confidence ratio in (0, 1]: winner_overlap / (winner_overlap
        + runner_up_overlap) from a *different* speaker, 1.0 when no runner-up
        exists. This is a derived overlap-ratio proxy, not a true model
        confidence - WhisperLiveKit's diarization backends don't expose one.
        """
        span_start = span.start
        span_end = max(span.start, span.end)
        segment_index = search_start

        while (
            segment_index < len(diarization_segments)
            and diarization_segments[segment_index].end <= span_start
        ):
            segment_index += 1

        candidates: List[Tuple[float, int]] = []  # (overlap_duration, raw_speaker_id)
        candidate_index = segment_index

        if span_end > span_start:
            while (
                candidate_index < len(diarization_segments)
                and diarization_segments[candidate_index].start < span_end
            ):
                diarization_segment = diarization_segments[candidate_index]
                overlap = self.intersection_duration(span, diarization_segment)
                if overlap > 0:
                    candidates.append((overlap, diarization_segment.speaker))
                candidate_index += 1
        elif segment_index < len(diarization_segments):
            diarization_segment = diarization_segments[segment_index]
            if diarization_segment.start <= span_start < diarization_segment.end:
                candidates.append((0.0, diarization_segment.speaker))

        speaker: Optional[int] = None
        confidence = 1.0
        if candidates:
            best_overlap, best_raw_speaker = max(candidates, key=lambda c: c[0])
            speaker = best_raw_speaker + 1
            runner_up_overlap = max(
                (overlap for overlap, raw_speaker in candidates if raw_speaker != best_raw_speaker),
                default=0.0,
            )
            total = best_overlap + runner_up_overlap
            confidence = (best_overlap / total) if total > 0 else 1.0

        # Preserve the previous behavior for an internal diarization gap: text
        # inside covered stream time stays visible under the default speaker.
        return (speaker if speaker is not None else 1), confidence, segment_index''',
        description=(
            "Tracks the runner-up diarization-segment overlap (from a different "
            "speaker) alongside the winner, deriving a confidence ratio instead "
            "of silently discarding it. Backend-agnostic: operates on "
            "SpeakerSegment turn boundaries, not a specific diarization model's "
            "internals."
        ),
    ),
    Patch(
        name="0004-speaker-confidence-build-segments-declarations",
        package="whisperlivekit",
        relative_path="tokens_alignment.py",
        old='''        segments: List[Segment] = []
        pending_tokens: List[ASRToken] = []
        pending_speaker: Optional[int] = None
        buffer_parts: List[str] = []''',
        new='''        segments: List[Segment] = []
        pending_tokens: List[ASRToken] = []
        pending_speaker: Optional[int] = None
        pending_min_confidence: Optional[float] = None
        buffer_parts: List[str] = []''',
        description="Adds tracking for the minimum speaker_confidence across a pending token group's constituent spans.",
    ),
    Patch(
        name="0005-speaker-confidence-flush-pending",
        package="whisperlivekit",
        relative_path="tokens_alignment.py",
        old='''        def flush_pending() -> None:
            nonlocal pending_tokens, pending_speaker
            if pending_tokens and pending_speaker is not None:
                segment = self._segment_from_token_group(pending_tokens, pending_speaker)
                if segment is not None:
                    segments.append(segment)
            pending_tokens = []
            pending_speaker = None''',
        new='''        def flush_pending() -> None:
            nonlocal pending_tokens, pending_speaker, pending_min_confidence
            if pending_tokens and pending_speaker is not None:
                segment = self._segment_from_token_group(
                    pending_tokens, pending_speaker, pending_min_confidence
                )
                if segment is not None:
                    segments.append(segment)
            pending_tokens = []
            pending_speaker = None
            pending_min_confidence = None''',
        description="Passes the tracked minimum confidence through to the emitted segment and resets it per group.",
    ),
    Patch(
        name="0006-speaker-confidence-call-site",
        package="whisperlivekit",
        relative_path="tokens_alignment.py",
        old='''            speaker, search_start = self._speaker_for_span(
                span,
                diarization_segments,
                search_start,
            )
            if pending_speaker is not None and speaker != pending_speaker:
                flush_pending()
            pending_speaker = speaker
            pending_tokens.extend(unit)''',
        new='''            speaker, confidence, search_start = self._speaker_for_span(
                span,
                diarization_segments,
                search_start,
            )
            if pending_speaker is not None and speaker != pending_speaker:
                flush_pending()
            pending_speaker = speaker
            pending_min_confidence = (
                confidence if pending_min_confidence is None else min(pending_min_confidence, confidence)
            )
            pending_tokens.extend(unit)''',
        description="Unpacks the new confidence return value and folds it into the running minimum for the current pending group.",
    ),
    Patch(
        name="0007-speaker-confidence-segment-builder",
        package="whisperlivekit",
        relative_path="tokens_alignment.py",
        old='''    @staticmethod
    def _segment_from_token_group(tokens: List[ASRToken], speaker: int) -> Optional[Segment]:
        """Build one output line from consecutive tokens for the same speaker."""
        segment = PuncSegment.from_tokens(tokens)
        if segment is not None:
            segment.speaker = speaker
            segment.start = min(token.start for token in tokens)
            segment.end = max(token.end for token in tokens)
        return segment''',
        new='''    @staticmethod
    def _segment_from_token_group(
        tokens: List[ASRToken], speaker: int, speaker_confidence: Optional[float] = None
    ) -> Optional[Segment]:
        """Build one output line from consecutive tokens for the same speaker."""
        segment = PuncSegment.from_tokens(tokens)
        if segment is not None:
            segment.speaker = speaker
            segment.speaker_confidence = speaker_confidence
            segment.start = min(token.start for token in tokens)
            segment.end = max(token.end for token in tokens)
        return segment''',
        description="Accepts and sets the new speaker_confidence field when building the output segment.",
    ),
    Patch(
        name="0008-speaker-confidence-segment-field",
        package="whisperlivekit",
        relative_path="timed_objects.py",
        old='''    tokens: Optional[List[ASRToken]] = None
    translation: Optional[Translation] = None

    @classmethod
    def from_tokens(''',
        new='''    tokens: Optional[List[ASRToken]] = None
    translation: Optional[Translation] = None
    speaker_confidence: Optional[float] = None

    @classmethod
    def from_tokens(''',
        description="Adds the speaker_confidence field to the Segment dataclass.",
    ),
    Patch(
        name="0009-speaker-confidence-to-dict",
        package="whisperlivekit",
        relative_path="timed_objects.py",
        old='''        if self.translation:
            _dict['translation'] = self.translation
        if self.detected_language:
            _dict['detected_language'] = self.detected_language
        return _dict''',
        new='''        if self.translation:
            _dict['translation'] = self.translation
        if self.detected_language:
            _dict['detected_language'] = self.detected_language
        if self.speaker_confidence is not None:
            _dict['speaker_confidence'] = round(self.speaker_confidence, 3)
        return _dict''',
        description="Includes speaker_confidence in the wire-format JSON when set.",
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
