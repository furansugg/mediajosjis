from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.config import resolve_binary
from app.models import TranscriptSegment, TranscriptWord

_WORD_CLEAN_RE = re.compile(r"[^\w]+", re.UNICODE)
_SENTENCE_END_RE = re.compile(r"[.!?…]+[\"'”’)\]]*$")
_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")
_MEAN_VOL_RE = re.compile(r"mean_volume:\s*(-?[0-9.]+)\s*dB")


@dataclass
class SilenceInterval:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class BoundaryOptimizationResult:
    start_sec: float
    end_sec: float
    original_start: float
    original_end: float
    methods: list[str]


def normalize_word_timings(words: list[TranscriptWord]) -> list[TranscriptWord]:
    """Fix YouTube json3 rolling-caption end-time inflation where last word inherits 3-5s display duration."""
    if not words:
        return []
    ordered = sorted(words, key=lambda w: (w.start, w.end))
    normalized: list[TranscriptWord] = []
    for i, w in enumerate(ordered):
        start = float(w.start)
        end = max(float(w.end), start + 0.05)
        raw_dur = end - start
        next_start = float(ordered[i + 1].start) if i + 1 < len(ordered) else None

        # YouTube json3 last-word-of-line inflation: end overshoots next_start (rolling 2-line display)
        if next_start is not None and end > next_start + 0.02:
            est_spoken = max(0.22, min(0.85, len(w.text) * 0.075 + 0.16))
            # Real word finished before next word began; estimate spoken end while preserving real pauses
            end = max(start + 0.08, min(next_start, start + est_spoken))
        elif next_start is None and raw_dur > 1.8:
            est_spoken = max(0.30, min(0.95, len(w.text) * 0.08 + 0.20))
            end = start + est_spoken

        normalized.append(TranscriptWord(text=w.text, start=round(start, 3), end=round(end, 3)))
    return normalized


def flatten_transcript_words(segments: list[TranscriptSegment]) -> list[TranscriptWord]:
    """Flatten segments into sorted, normalized word-level timestamps."""
    words: list[TranscriptWord] = []
    for seg in segments:
        if seg.words:
            for w in seg.words:
                txt = w.text.strip()
                if txt:
                    words.append(
                        TranscriptWord(
                            text=txt,
                            start=float(w.start),
                            end=max(float(w.end), float(w.start) + 0.05),
                        )
                    )
        else:
            tokens = seg.text.strip().split()
            if not tokens:
                continue
            seg_start = float(seg.start)
            seg_end = max(float(seg.end), seg_start + 0.2)
            step = (seg_end - seg_start) / len(tokens)
            for idx, tok in enumerate(tokens):
                words.append(
                    TranscriptWord(
                        text=tok,
                        start=round(seg_start + idx * step, 3),
                        end=round(seg_start + (idx + 1) * step, 3),
                    )
                )
    return normalize_word_timings(words)


def _norm_token(text: str) -> str:
    return _WORD_CLEAN_RE.sub("", text.lower()).strip()


def match_quote_timestamp(
    words: list[TranscriptWord],
    quote: str,
    approx_sec: float,
    *,
    is_end: bool,
    search_window_sec: float = 14.0,
) -> float | None:
    """Locate a short LLM-returned opening/closing quote in word-level timestamps."""
    q_tokens = [_norm_token(t) for t in quote.split() if _norm_token(t)]
    if len(q_tokens) < 2 or not words:
        return None
    q_tokens = q_tokens[:6] if not is_end else q_tokens[-6:]

    # Collect indices inside search window around approx_sec
    win_indices = [
        i
        for i, w in enumerate(words)
        if (approx_sec - search_window_sec) <= w.start <= (approx_sec + search_window_sec)
    ]
    if not win_indices:
        return None

    best_score = 0.0
    best_dist = float("inf")
    best_ts: float | None = None
    n_q = len(q_tokens)

    for idx in win_indices:
        if idx + n_q > len(words):
            continue
        window = words[idx : idx + n_q]
        w_tokens = [_norm_token(w.text) for w in window]
        # Exact + prefix match score
        matches = 0.0
        for qt, wt in zip(q_tokens, w_tokens):
            if not wt:
                continue
            if qt == wt:
                matches += 1.0
            elif len(qt) >= 4 and (wt.startswith(qt[:4]) or qt.startswith(wt[:4])):
                matches += 0.6
        ratio = matches / n_q
        if ratio < 0.65:
            continue
        candidate_ts = window[-1].end if is_end else window[0].start
        dist = abs(candidate_ts - approx_sec)
        if ratio > best_score or (abs(ratio - best_score) < 0.01 and dist < best_dist):
            best_score = ratio
            best_dist = dist
            best_ts = candidate_ts

    return best_ts


def _find_natural_start_candidates(words: list[TranscriptWord]) -> list[tuple[float, float, float]]:
    """Return list of (word_start, prev_word_end, priority_weight) for natural sentence/pause starts."""
    if not words:
        return []
    candidates: list[tuple[float, float, float]] = [(words[0].start, 0.0, 2.0)]
    for i in range(1, len(words)):
        prev_w = words[i - 1]
        cur_w = words[i]
        gap = cur_w.start - prev_w.end
        is_sent_end = bool(_SENTENCE_END_RE.search(prev_w.text))
        if is_sent_end and gap >= 0.15:
            candidates.append((cur_w.start, prev_w.end, 4.5))
        elif is_sent_end:
            candidates.append((cur_w.start, prev_w.end, 3.5))
        elif gap >= 0.55:
            candidates.append((cur_w.start, prev_w.end, 2.2))
        elif gap >= 0.30:
            candidates.append((cur_w.start, prev_w.end, 1.0))
    return candidates


def _find_natural_end_candidates(words: list[TranscriptWord]) -> list[tuple[float, float, float]]:
    """Return list of (word_end, next_word_start, priority_weight) for natural sentence/pause ends."""
    if not words:
        return []
    candidates: list[tuple[float, float, float]] = []
    for i in range(len(words) - 1):
        cur_w = words[i]
        next_w = words[i + 1]
        gap = next_w.start - cur_w.end
        is_sent_end = bool(_SENTENCE_END_RE.search(cur_w.text))
        if is_sent_end and gap >= 0.20:
            candidates.append((cur_w.end, next_w.start, 4.5))
        elif is_sent_end:
            candidates.append((cur_w.end, next_w.start, 3.5))
        elif gap >= 0.55:
            candidates.append((cur_w.end, next_w.start, 2.0))
        elif gap >= 0.30:
            candidates.append((cur_w.end, next_w.start, 0.9))
    candidates.append((words[-1].end, words[-1].end + 1.0, 2.5))
    return candidates


def snap_to_transcript_boundaries(
    start_sec: float,
    end_sec: float,
    *,
    words: list[TranscriptWord],
    video_duration: float,
    min_duration: float,
    max_duration: float,
    start_quote: str = "",
    end_quote: str = "",
    pre_pad: float = 0.14,
    post_pad: float = 0.24,
) -> tuple[float, float, list[str]]:
    """Snap start/end using LLM quotes + sentence/pause word boundaries without cutting mid-word."""
    methods: list[str] = []
    s = max(0.0, min(float(start_sec), max(0.0, video_duration - 1.0)))
    e = max(s + 1.0, min(float(end_sec), video_duration))

    if not words:
        return s, e, methods

    # 1. Anchor to LLM start_quote / end_quote if provided
    quote_matched_start = False
    quote_matched_end = False
    if start_quote.strip():
        q_start = match_quote_timestamp(words, start_quote, s, is_end=False)
        if q_start is not None:
            s = q_start
            quote_matched_start = True
            methods.append("start_quote")

    if end_quote.strip():
        q_end = match_quote_timestamp(words, end_quote, e, is_end=True)
        if q_end is not None and q_end > s + 2.0:
            e = q_end
            quote_matched_end = True
            methods.append("end_quote")

    # 2. Snap start to nearest clean sentence/pause boundary (unless exact quote already anchored)
    start_cands = _find_natural_start_candidates(words)
    if not quote_matched_start and start_cands:
        max_shift = 4.0
        best_s: tuple[float, float, float] | None = None
        best_cost = float("inf")
        for w_start, prev_end, weight in start_cands:
            dist = abs(w_start - s)
            if dist > max_shift:
                continue
            # Slight preference for moving slightly earlier to catch full opening word/hook
            bias = 0.85 if w_start <= s else 1.05
            cost = (dist * bias) / weight
            if cost < best_cost:
                best_cost = cost
                best_s = (w_start, prev_end, weight)
        if best_s is not None:
            w_start, prev_end, _ = best_s
            # Add natural pre-roll padding without bleeding into previous word
            safe_pad = min(pre_pad, max(0.0, (w_start - prev_end) * 0.45)) if prev_end > 0 else pre_pad
            s = max(0.0, w_start - safe_pad)
            methods.append("start_sentence_snap")
    else:
        # Even when quote-matched, add small safe pre-roll before opening word
        prev_words = [w for w in words if w.end <= s + 0.02]
        prev_end = prev_words[-1].end if prev_words else 0.0
        safe_pad = min(pre_pad, max(0.0, (s - prev_end) * 0.45)) if prev_words else min(pre_pad, s)
        s = max(0.0, s - safe_pad)

    # 3. Snap end to nearest clean sentence/pause boundary respecting [min_duration, max_duration]
    effective_min = min(min_duration, max(2.0, video_duration - s))
    effective_max = min(max_duration, max(effective_min, video_duration - s))
    end_cands = _find_natural_end_candidates(words)

    if not quote_matched_end and end_cands:
        max_shift = 5.0
        best_e: tuple[float, float, float] | None = None
        best_cost = float("inf")
        for w_end, next_start, weight in end_cands:
            dur = w_end - s
            if dur < effective_min - 1.5 or dur > effective_max + 0.5:
                continue
            dist = abs(w_end - e)
            if dist > max_shift and effective_min <= (e - s) <= effective_max:
                continue
            cost = dist / weight
            if cost < best_cost:
                best_cost = cost
                best_e = (w_end, next_start, weight)
        if best_e is not None:
            w_end, next_start, _ = best_e
            gap_after = next_start - w_end
            if gap_after < 0.06:
                # Tight back-to-back transition: trim slightly before next word onset to avoid clipping its first consonant
                e = min(video_duration, s + effective_max, max(s + 1.5, w_end - 0.03))
            else:
                safe_pad = min(post_pad, gap_after * 0.55)
                e = min(video_duration, s + effective_max, w_end + safe_pad)
            methods.append("end_sentence_snap")
    else:
        next_words = [w for w in words if w.start >= e - 0.02]
        next_start = next_words[0].start if next_words else video_duration
        safe_pad = min(post_pad, max(0.0, (next_start - e) * 0.55))
        e = min(video_duration, e + safe_pad)

    # 4. Prevent mid-word cuts only on realistic spoken word spans (<= 2.2s, ignoring coarse fallback segments)
    for w in words:
        w_dur = w.end - w.start
        if w_dur <= 2.2 and (w.start + 0.04) < s < (w.end - 0.04):
            s = max(0.0, w.start - 0.06)
            methods.append("avoid_midword_start")
            break
    for w in words:
        w_dur = w.end - w.start
        if w_dur <= 2.2 and (w.start + 0.04) < e < (w.end - 0.04):
            if (w.end - s) <= max_duration + 0.5 and w.end <= video_duration:
                e = min(video_duration, w.end + 0.08)
                methods.append("avoid_midword_end")
            elif (w.start - s) >= effective_min:
                e = max(s + effective_min, w.start - 0.04)
                methods.append("avoid_midword_end")
            break

    # Final hard clamp respecting [effective_min, max_duration] and video_duration
    s = max(0.0, min(s, max(0.0, video_duration - 2.0)))
    if e - s > max_duration:
        e = s + max_duration
    elif (e - s) < effective_min and video_duration >= effective_min:
        e = min(video_duration, s + effective_min)
        if (e - s) < effective_min:
            s = max(0.0, e - effective_min)
    e = min(video_duration, max(s + 1.5, e))
    return round(s, 3), round(e, 3), methods


def _run_silencedetect_pass(
    ffmpeg_bin: str,
    media_path: Path,
    win_start: float,
    win_dur: float,
    noise_db: float,
    min_silence_dur: float,
) -> tuple[list[SilenceInterval], float | None]:
    win_end = win_start + win_dur
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-nostats",
        "-ss",
        f"{win_start:.3f}",
        "-t",
        f"{win_dur:.3f}",
        "-i",
        str(media_path.resolve()),
        "-vn",
        "-af",
        f"volumedetect,silencedetect=noise={noise_db:.1f}dB:d={min_silence_dur}",
        "-f",
        "null",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15.0, check=False)
    except Exception:
        return [], None

    stderr = proc.stderr or ""
    mean_vol: float | None = None
    mv = _MEAN_VOL_RE.search(stderr)
    if mv:
        try:
            mean_vol = float(mv.group(1))
        except ValueError:
            mean_vol = None

    intervals: list[SilenceInterval] = []
    cur_start: float | None = None

    for line in stderr.splitlines():
        ms = _SILENCE_START_RE.search(line)
        if ms:
            cur_start = win_start + float(ms.group(1))
            continue
        me = _SILENCE_END_RE.search(line)
        if me:
            end_abs = win_start + float(me.group(1))
            start_abs = cur_start if cur_start is not None else win_start
            if end_abs > start_abs:
                intervals.append(SilenceInterval(start=round(start_abs, 3), end=round(end_abs, 3)))
            cur_start = None

    if cur_start is not None and win_end > cur_start:
        intervals.append(SilenceInterval(start=round(cur_start, 3), end=round(win_end, 3)))

    return intervals, mean_vol


def detect_silence_near(
    media_path: Path,
    center_sec: float,
    *,
    video_duration: float,
    window_radius: float = 3.5,
    noise_db: float = -32.0,
    min_silence_dur: float = 0.20,
    ffmpeg_path: str = "ffmpeg",
) -> list[SilenceInterval]:
    """Run fast FFmpeg silencedetect with adaptive BGM fallback (handles YouTube videos with background music)."""
    win_start = max(0.0, center_sec - window_radius)
    win_end = min(video_duration, center_sec + window_radius)
    win_dur = win_end - win_start
    if win_dur <= 0.3 or not media_path.is_file():
        return []

    ffmpeg_bin = resolve_binary(ffmpeg_path, "ffmpeg")
    intervals, mean_vol = _run_silencedetect_pass(
        ffmpeg_bin, media_path, win_start, win_dur, noise_db, min_silence_dur
    )
    if intervals or mean_vol is None:
        return intervals

    # Adaptive retry for videos with soft background music (e.g. mean_volume around -16dB -> try -25dB)
    adaptive_db = max(noise_db + 3.0, min(-20.0, mean_vol - 9.0))
    if adaptive_db > noise_db + 2.0:
        intervals, _ = _run_silencedetect_pass(
            ffmpeg_bin, media_path, win_start, win_dur, adaptive_db, max(0.18, min_silence_dur)
        )
    return intervals


def refine_boundaries_with_audio_silence(
    media_path: Path,
    start_sec: float,
    end_sec: float,
    *,
    video_duration: float,
    min_duration: float,
    max_duration: float,
    ffmpeg_path: str = "ffmpeg",
    max_shift_start: float = 2.0,
    max_shift_end: float = 2.5,
) -> tuple[float, float, list[str]]:
    """Refine start/end timestamps to acoustic silence pauses via FFmpeg silencedetect."""
    methods: list[str] = []
    s = float(start_sec)
    e = float(end_sec)

    # Refine start: aim for the trailing edge of a silence pause just before speech starts
    start_silences = detect_silence_near(
        media_path,
        s,
        video_duration=video_duration,
        window_radius=max_shift_start + 1.0,
        ffmpeg_path=ffmpeg_path,
    )
    if start_silences:
        # Target point inside silence = min(iv.end - 0.08, mid) so we leave a tiny clean breath-in
        best_s: float | None = None
        best_dist = float("inf")
        for iv in start_silences:
            if iv.duration < 0.18:
                continue
            lead_in = min(0.12, iv.duration * 0.45)
            candidate = max(iv.start, iv.end - lead_in)
            dist = abs(candidate - s)
            if dist <= max_shift_start and dist < best_dist:
                if (e - candidate) >= min(min_duration, video_duration) - 1.0 and (e - candidate) <= max_duration:
                    best_dist = dist
                    best_s = candidate
        if best_s is not None:
            s = max(0.0, best_s)
            methods.append("audio_silence_start")

    # Refine end: aim for the leading edge of a silence pause right after final spoken word
    end_silences = detect_silence_near(
        media_path,
        e,
        video_duration=video_duration,
        window_radius=max_shift_end + 1.0,
        ffmpeg_path=ffmpeg_path,
    )
    if end_silences:
        best_e: float | None = None
        best_dist = float("inf")
        for iv in end_silences:
            if iv.duration < 0.18:
                continue
            tail = min(0.18, iv.duration * 0.5)
            candidate = min(iv.end, iv.start + tail)
            dist = abs(candidate - e)
            dur = candidate - s
            if dist <= max_shift_end and dist < best_dist:
                if dur >= min(min_duration, video_duration) - 1.0 and dur <= max_duration:
                    best_dist = dist
                    best_e = candidate
        if best_e is not None:
            e = min(video_duration, best_e)
            methods.append("audio_silence_end")

    return round(s, 3), round(e, 3), methods


def optimize_clip_boundaries(
    *,
    start_sec: float,
    end_sec: float,
    video_duration: float,
    min_duration: float,
    max_duration: float,
    transcript: list[TranscriptSegment],
    media_path: Path | None = None,
    start_quote: str = "",
    end_quote: str = "",
    ffmpeg_path: str = "ffmpeg",
    use_audio_silence: bool = True,
    log_fn: Callable[[str], None] | None = None,
) -> BoundaryOptimizationResult:
    """Full 2-stage start/end optimization: quote+sentence/pause snap + FFmpeg acoustic silence refinement."""
    orig_s = round(float(start_sec), 3)
    orig_e = round(float(end_sec), 3)
    methods: list[str] = []

    words = flatten_transcript_words(transcript)
    s, e, text_methods = snap_to_transcript_boundaries(
        orig_s,
        orig_e,
        words=words,
        video_duration=video_duration,
        min_duration=min_duration,
        max_duration=max_duration,
        start_quote=start_quote,
        end_quote=end_quote,
    )
    methods.extend(text_methods)

    if use_audio_silence and media_path and media_path.is_file():
        s, e, audio_methods = refine_boundaries_with_audio_silence(
            media_path,
            s,
            e,
            video_duration=video_duration,
            min_duration=min_duration,
            max_duration=max_duration,
            ffmpeg_path=ffmpeg_path,
        )
        methods.extend(audio_methods)

    if log_fn and (abs(s - orig_s) >= 0.05 or abs(e - orig_e) >= 0.05):
        tag = "+".join(dict.fromkeys(methods)) if methods else "clamped"
        log_fn(
            f"Boundary optimized: {orig_s:.2f}s–{orig_e:.2f}s -> {s:.2f}s–{e:.2f}s "
            f"(dur {e - s:.1f}s | {tag})"
        )

    return BoundaryOptimizationResult(
        start_sec=round(s, 2),
        end_sec=round(e, 2),
        original_start=orig_s,
        original_end=orig_e,
        methods=list(dict.fromkeys(methods)),
    )
