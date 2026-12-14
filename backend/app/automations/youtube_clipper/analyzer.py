from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from app.automations.youtube_clipper.boundary_optimizer import optimize_clip_boundaries
from app.core.llm import NineRouterClient, NineRouterError
from app.models import (
    AppSettingsDTO,
    ClipJobConfig,
    ClipSuggestion,
    HeatmapPoint,
    TranscriptSegment,
)


def _format_ts(sec: float) -> str:
    sec_i = max(0, int(sec))
    m, s = divmod(sec_i, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _sanitize_hashtags(tags: list[Any], add_shorts: bool) -> list[str]:
    clean: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        t = re.sub(r"[^a-zA-Z0-9_]", "", str(raw).lstrip("#").strip())
        if not t:
            continue
        tag = f"#{t}"
        if tag.lower() not in seen:
            seen.add(tag.lower())
            clean.append(tag)
    if add_shorts and "#shorts" not in seen:
        clean.insert(0, "#Shorts")
    return clean[:8]


def _overlap_ratio(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    inter = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    min_len = max(0.1, min(a_end - a_start, b_end - b_start))
    return inter / min_len


def _sanitize_suggestions(
    raw_items: list[dict[str, Any]],
    *,
    video_duration: float,
    min_duration: int,
    max_duration: int,
    clip_count: int,
    add_shorts: bool,
) -> list[ClipSuggestion]:
    effective_min = min(float(min_duration), max(3.0, video_duration))
    effective_max = min(float(max_duration), max(effective_min, video_duration))

    parsed: list[ClipSuggestion] = []
    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            continue
        try:
            start = float(item.get("start_sec", item.get("start", 0)))
            end = float(item.get("end_sec", item.get("end", 0)))
        except (TypeError, ValueError):
            continue

        start = max(0.0, min(start, max(0.0, video_duration - 2.0)))
        if end <= start:
            end = min(video_duration, start + effective_min)

        dur = end - start
        if dur < effective_min and video_duration >= effective_min:
            end = min(video_duration, start + effective_min)
            if end - start < effective_min:
                start = max(0.0, end - effective_min)
        elif dur > effective_max:
            end = start + effective_max

        end = min(video_duration, end)
        if end - start < 2.0:
            continue

        title = str(item.get("title") or f"Highlight Clip #{idx + 1}").strip()
        if len(title) > 95:
            title = title[:92].rstrip() + "..."
        description = str(item.get("description") or "").strip()
        hashtags = _sanitize_hashtags(
            item.get("hashtags") if isinstance(item.get("hashtags"), list) else [],
            add_shorts=add_shorts,
        )
        try:
            score = int(item.get("viral_score", 78))
        except (TypeError, ValueError):
            score = 78
        score = max(1, min(100, score))
        reason = str(item.get("hook_reason") or item.get("reason") or "High-engagement segment").strip()
        start_quote = str(item.get("start_quote") or "").strip()
        end_quote = str(item.get("end_quote") or "").strip()

        parsed.append(
            ClipSuggestion(
                start_sec=round(start, 2),
                end_sec=round(end, 2),
                title=title,
                description=description,
                hashtags=hashtags,
                viral_score=score,
                hook_reason=reason,
                start_quote=start_quote,
                end_quote=end_quote,
            )
        )

    # Sort by viral_score descending and deduplicate overlapping windows
    parsed.sort(key=lambda c: c.viral_score, reverse=True)
    selected: list[ClipSuggestion] = []
    for cand in parsed:
        if any(_overlap_ratio(cand.start_sec, cand.end_sec, s.start_sec, s.end_sec) > 0.35 for s in selected):
            continue
        selected.append(cand)
        if len(selected) >= clip_count:
            break

    # Order chronologically for easier review
    selected.sort(key=lambda c: c.start_sec)
    return selected


def build_fallback_clips(
    *,
    video_title: str,
    video_duration: float,
    heatmap: list[HeatmapPoint],
    clip_count: int,
    min_duration: int,
    max_duration: int,
    add_shorts: bool,
) -> list[ClipSuggestion]:
    """Deterministic fallback using YouTube Most-Replayed heatmap peaks or even segmentation."""
    if video_duration <= 2.0:
        return []

    target_dur = min(video_duration, max(float(min_duration), min(float(max_duration), 42.0)))
    base_title = video_title[:65].strip() or "YouTube Highlight"
    raw_candidates: list[dict[str, Any]] = []

    if heatmap:
        ranked = sorted(heatmap, key=lambda p: p.value, reverse=True)
        for pt in ranked:
            center = (pt.start_time + pt.end_time) / 2.0
            start = max(0.0, center - target_dur * 0.35)
            end = min(video_duration, start + target_dur)
            start = max(0.0, end - target_dur)
            score = int(60 + min(39, pt.value * 39))
            raw_candidates.append(
                {
                    "start_sec": start,
                    "end_sec": end,
                    "title": f"{base_title} ({_format_ts(start)})",
                    "description": f"Momen paling sering diputar ulang dari: {video_title}",
                    "hashtags": ["#Shorts", "#YouTubeShorts", "#Highlights"],
                    "viral_score": score,
                    "hook_reason": f"YouTube Most Replayed peak (intensity {pt.value:.2f})",
                }
            )
            if len(raw_candidates) >= clip_count * 4:
                break

    if not raw_candidates:
        # Evenly distributed windows across the video
        usable = max(1.0, video_duration - target_dur)
        slots = max(1, clip_count)
        for i in range(slots):
            if slots == 1:
                start = max(0.0, (video_duration - target_dur) / 2.0)
            else:
                start = (usable * i) / (slots - 1)
            end = min(video_duration, start + target_dur)
            raw_candidates.append(
                {
                    "start_sec": start,
                    "end_sec": end,
                    "title": f"{base_title} — Part {i + 1}",
                    "description": f"Cuplikan pilihan dari: {video_title}",
                    "hashtags": ["#Shorts", "#Clip", "#Highlights"],
                    "viral_score": 72,
                    "hook_reason": "Auto-segmented fallback highlight",
                }
            )

    return _sanitize_suggestions(
        raw_candidates,
        video_duration=video_duration,
        min_duration=min_duration,
        max_duration=max_duration,
        clip_count=clip_count,
        add_shorts=add_shorts,
    )


def _chunk_transcript(segments: list[TranscriptSegment], max_chars: int = 14000) -> list[list[TranscriptSegment]]:
    chunks: list[list[TranscriptSegment]] = []
    cur: list[TranscriptSegment] = []
    cur_len = 0
    for seg in segments:
        line_len = len(seg.text) + 14
        if cur and cur_len + line_len > max_chars:
            chunks.append(cur)
            # Keep small overlap (last 5 segments) so boundary moments are not split
            cur = cur[-5:]
            cur_len = sum(len(s.text) + 14 for s in cur)
        cur.append(seg)
        cur_len += line_len
    if cur:
        chunks.append(cur)
    return chunks


def _build_prompt(
    *,
    video_title: str,
    video_duration: float,
    chunk: list[TranscriptSegment],
    heatmap: list[HeatmapPoint],
    clip_count: int,
    min_duration: int,
    max_duration: int,
) -> list[dict[str, str]]:
    chunk_start = chunk[0].start
    chunk_end = chunk[-1].end
    lines: list[str] = []
    for idx, s in enumerate(chunk):
        eff_end = s.end
        if idx + 1 < len(chunk) and eff_end > chunk[idx + 1].start:
            eff_end = max(s.start + 0.2, chunk[idx + 1].start)
        if idx > 0:
            prev_s = chunk[idx - 1]
            prev_end = min(prev_s.end, s.start) if prev_s.end > s.start else prev_s.end
            # Check real last-word pause if word-level timing exists
            if prev_s.words:
                lw = prev_s.words[-1]
                est_end = min(s.start, lw.start + max(0.22, min(0.85, len(lw.text) * 0.075 + 0.16)))
                prev_end = min(prev_end, est_end)
            gap = s.start - prev_end
            if gap >= 0.45:
                lines.append(f"  [PAUSE {gap:.1f}s]")
        lines.append(f"[{s.start:.1f}s-{eff_end:.1f}s] {s.text}")
    transcript_block = "\n".join(lines)

    heatmap_hint = ""
    if heatmap:
        peaks = sorted(
            [p for p in heatmap if chunk_start <= p.start_time <= chunk_end],
            key=lambda p: p.value,
            reverse=True,
        )[:5]
        if peaks:
            peak_str = ", ".join(f"{p.start_time:.0f}s (score {p.value:.2f})" for p in peaks)
            heatmap_hint = f"\nYouTube Most-Replayed peaks in this window: {peak_str}\n"

    system_msg = (
        "You are an expert short-form video editor specializing in viral YouTube Shorts. "
        "You analyze timestamped video transcripts and pick the most engaging, self-contained clips. "
        "Pay close attention to [start-end] timestamps and [PAUSE] markers so clips start cleanly on a "
        "complete opening sentence/hook and end cleanly right after a complete closing sentence/punchline. "
        "Write titles, descriptions, and hook reasons in the SAME language as the video transcript. "
        "Return ONLY valid JSON matching the requested schema, with no extra commentary."
    )

    user_msg = (
        f"Video title: {video_title}\n"
        f"Total video duration: {video_duration:.1f} seconds\n"
        f"Transcript window: {chunk_start:.1f}s to {chunk_end:.1f}s\n"
        f"{heatmap_hint}\n"
        f"Task: Select up to {clip_count} of the BEST standalone highlight clips for YouTube Shorts.\n"
        f"Rules:\n"
        f"1. Each clip duration MUST be between {min_duration} and {max_duration} seconds.\n"
        f"2. NEVER cut mid-sentence or mid-word. Align start_sec and end_sec to natural sentence boundaries or [PAUSE] breaks.\n"
        f"3. Provide exact `start_quote` (first 3-5 spoken words of the clip) and `end_quote` (last 3-5 spoken words of the clip) verbatim from the transcript for millisecond alignment.\n"
        f"4. Do NOT overlap clips.\n"
        f"5. Titles must be catchy, clickable, and <= 85 characters.\n"
        f"6. Return ONLY a JSON object in this exact format:\n"
        f'{{\n'
        f'  "clips": [\n'
        f'    {{\n'
        f'      "start_sec": 12.5,\n'
        f'      "end_sec": 54.0,\n'
        f'      "start_quote": "first 3 to 5 words",\n'
        f'      "end_quote": "last 3 to 5 words",\n'
        f'      "title": "Catchy Shorts title",\n'
        f'      "description": "Short engaging summary + CTA",\n'
        f'      "hashtags": ["#Shorts", "#Topic1", "#Topic2"],\n'
        f'      "viral_score": 88,\n'
        f'      "hook_reason": "Why the opening grabs attention"\n'
        f'    }}\n'
        f'  ]\n'
        f'}}\n\n'
        f"Transcript:\n{transcript_block}"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def _apply_boundary_optimization(
    clips: list[ClipSuggestion],
    *,
    video_duration: float,
    transcript: list[TranscriptSegment],
    config: ClipJobConfig,
    settings: AppSettingsDTO,
    source_video_path: Path | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> list[ClipSuggestion]:
    if not config.smart_boundary_snap or not clips:
        return clips

    refined: list[ClipSuggestion] = []
    for idx, c in enumerate(clips, start=1):
        res = optimize_clip_boundaries(
            start_sec=c.start_sec,
            end_sec=c.end_sec,
            video_duration=video_duration,
            min_duration=float(config.min_duration),
            max_duration=float(config.max_duration),
            transcript=transcript,
            media_path=source_video_path,
            start_quote=c.start_quote,
            end_quote=c.end_quote,
            ffmpeg_path=settings.ffmpeg_path,
            use_audio_silence=source_video_path is not None and source_video_path.is_file(),
            log_fn=(lambda m, i=idx: log_fn(f"Clip #{i}: {m}")) if log_fn else None,
        )
        refined.append(
            c.model_copy(
                update={
                    "start_sec": res.start_sec,
                    "end_sec": res.end_sec,
                }
            )
        )

    # Ensure chronological order and avoid introducing severe overlap after snapping
    refined.sort(key=lambda c: c.start_sec)
    deduped: list[ClipSuggestion] = []
    for cand in refined:
        if any(_overlap_ratio(cand.start_sec, cand.end_sec, s.start_sec, s.end_sec) > 0.5 for s in deduped):
            continue
        deduped.append(cand)
    return deduped


async def analyze_highlights(
    *,
    video_title: str,
    video_duration: float,
    transcript: list[TranscriptSegment],
    heatmap: list[HeatmapPoint],
    config: ClipJobConfig,
    settings: AppSettingsDTO,
    source_video_path: Path | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> tuple[list[ClipSuggestion], str]:
    """Select highlight clips via local 9router AI, falling back cleanly to heatmap/rule-based."""

    def _log(msg: str) -> None:
        if log_fn:
            log_fn(msg)

    if not config.use_ai or not transcript:
        reason = "AI disabled by user" if not config.use_ai else "No transcript available"
        _log(f"Using Heatmap/rule-based clip selector ({reason})")
        clips = build_fallback_clips(
            video_title=video_title,
            video_duration=video_duration,
            heatmap=heatmap,
            clip_count=config.clip_count,
            min_duration=config.min_duration,
            max_duration=config.max_duration,
            add_shorts=config.add_shorts_hashtag,
        )
        clips = _apply_boundary_optimization(
            clips,
            video_duration=video_duration,
            transcript=transcript,
            config=config,
            settings=settings,
            source_video_path=source_video_path,
            log_fn=_log,
        )
        return clips, "fallback"

    client = NineRouterClient(base_url=settings.llm_base_url, api_key=settings.llm_api_key)
    preferred_model = config.model.strip() or settings.llm_default_model.strip()
    try:
        model_id = await client.resolve_model(preferred_model)
        _log(f"Analyzing transcript with 9router model '{model_id}' ({settings.llm_base_url})...")
        chunks = _chunk_transcript(transcript)
        per_chunk_target = max(config.clip_count, 3) if len(chunks) == 1 else max(2, config.clip_count)

        all_raw: list[dict[str, Any]] = []
        for idx, chunk in enumerate(chunks):
            if len(chunks) > 1:
                _log(f"Analyzing transcript chunk {idx + 1}/{len(chunks)}...")
            messages = _build_prompt(
                video_title=video_title,
                video_duration=video_duration,
                chunk=chunk,
                heatmap=heatmap,
                clip_count=per_chunk_target,
                min_duration=config.min_duration,
                max_duration=config.max_duration,
            )
            payload = await client.chat_json(messages, model=model_id)
            if isinstance(payload, dict) and isinstance(payload.get("clips"), list):
                all_raw.extend(payload["clips"])
            elif isinstance(payload, list):
                all_raw.extend(payload)

        clips = _sanitize_suggestions(
            all_raw,
            video_duration=video_duration,
            min_duration=config.min_duration,
            max_duration=config.max_duration,
            clip_count=config.clip_count,
            add_shorts=config.add_shorts_hashtag,
        )
        if clips:
            clips = _apply_boundary_optimization(
                clips,
                video_duration=video_duration,
                transcript=transcript,
                config=config,
                settings=settings,
                source_video_path=source_video_path,
                log_fn=_log,
            )
            _log(f"9router AI selected {len(clips)} clip(s) using model '{model_id}'")
            return clips, f"9router:{model_id}"
        _log("Warning: 9router returned no valid clip timestamps; falling back to Heatmap selector")
    except (NineRouterError, ValueError) as exc:
        hint = ""
        if "401" in str(exc):
            hint = " (Periksa API Key 9router di Settings atau pastikan provider upstream model tersebut sudah aktif/login di dashboard 9router)"
        _log(f"Warning: 9router analysis failed ({exc}){hint}; falling back to Heatmap selector")

    clips = build_fallback_clips(
        video_title=video_title,
        video_duration=video_duration,
        heatmap=heatmap,
        clip_count=config.clip_count,
        min_duration=config.min_duration,
        max_duration=config.max_duration,
        add_shorts=config.add_shorts_hashtag,
    )
    clips = _apply_boundary_optimization(
        clips,
        video_duration=video_duration,
        transcript=transcript,
        config=config,
        settings=settings,
        source_video_path=source_video_path,
        log_fn=_log,
    )
    return clips, "fallback"
