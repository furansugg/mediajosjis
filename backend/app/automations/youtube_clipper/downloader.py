from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import yt_dlp

from app.config import resolve_binary
from app.models import HeatmapPoint, ProbeVideoResponse, TranscriptSegment, TranscriptWord


@dataclass
class SourceDownloadResult:
    youtube_id: str
    url: str
    title: str
    channel: str
    duration_sec: float
    thumbnail_url: str
    video_path: Path
    transcript: list[TranscriptSegment]
    heatmap: list[HeatmapPoint]
    caption_source: str


def _parse_heatmap(info: dict[str, Any]) -> list[HeatmapPoint]:
    raw = info.get("heatmap") or []
    points: list[HeatmapPoint] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            points.append(
                HeatmapPoint(
                    start_time=float(item.get("start_time", 0.0)),
                    end_time=float(item.get("end_time", 0.0)),
                    value=float(item.get("value", 0.0)),
                )
            )
        except (TypeError, ValueError):
            continue
    return points


def _select_caption_language(info: dict[str, Any], preferred: str = "auto") -> tuple[str | None, bool]:
    """Return (lang_code, is_auto) for best available subtitles."""
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    orig_lang = str(info.get("language") or "").strip()

    candidates: list[str] = []
    if preferred and preferred != "auto":
        candidates.append(preferred)
    if orig_lang:
        candidates.append(orig_lang)
    candidates.extend(["id", "en", "en-orig", "en-US", "en-GB"])

    def _find_in(source: dict[str, Any]) -> str | None:
        if not source:
            return None
        for lang in candidates:
            if lang in source and source[lang]:
                return lang
            # Match prefix e.g. 'id-ID' or 'en-...'
            for key in source.keys():
                if key.lower().startswith(lang.lower() + "-") and source[key]:
                    return key
        # Fall back to any non-live-chat language
        for key, fmts in source.items():
            if key != "live_chat" and fmts:
                return key
        return None

    m_lang = _find_in(manual)
    if m_lang:
        return m_lang, False
    a_lang = _find_in(auto)
    if a_lang:
        return a_lang, True
    return None, False


def parse_json3_transcript(raw_data: dict[str, Any]) -> list[TranscriptSegment]:
    """Parse YouTube json3 subtitle file into TranscriptSegments with word-level timestamps."""
    events = raw_data.get("events") or []
    segments: list[TranscriptSegment] = []

    for idx, ev in enumerate(events):
        segs = ev.get("segs")
        if not segs:
            continue
        start_ms = int(ev.get("tStartMs", 0))
        dur_ms = int(ev.get("dDurationMs", 0))
        if dur_ms <= 0 and idx + 1 < len(events):
            next_start = int(events[idx + 1].get("tStartMs", start_ms + 2000))
            dur_ms = max(500, min(6000, next_start - start_ms))
        if dur_ms <= 0:
            dur_ms = 2500

        words: list[TranscriptWord] = []
        raw_parts: list[str] = []
        for s_idx, seg in enumerate(segs):
            txt = str(seg.get("utf8", ""))
            clean_txt = txt.replace("\n", " ").strip()
            if not clean_txt:
                continue
            raw_parts.append(clean_txt)
            offset_ms = int(seg.get("tOffsetMs", 0))
            w_start = (start_ms + offset_ms) / 1000.0
            # Estimate word end from next segment's offset or event end
            next_offset_ms = None
            for nxt in segs[s_idx + 1 :]:
                if str(nxt.get("utf8", "")).strip():
                    next_offset_ms = int(nxt.get("tOffsetMs", dur_ms))
                    break
            w_end = (start_ms + (next_offset_ms if next_offset_ms is not None else dur_ms)) / 1000.0
            if w_end <= w_start:
                w_end = w_start + 0.25

            # Split multi-word seg evenly if needed
            sub_words = clean_txt.split()
            if len(sub_words) == 1:
                words.append(TranscriptWord(text=sub_words[0], start=round(w_start, 3), end=round(w_end, 3)))
            else:
                step = (w_end - w_start) / len(sub_words)
                for i, sw in enumerate(sub_words):
                    words.append(
                        TranscriptWord(
                            text=sw,
                            start=round(w_start + i * step, 3),
                            end=round(w_start + (i + 1) * step, 3),
                        )
                    )

        full_text = re.sub(r"\s+", " ", " ".join(raw_parts)).strip()
        if not full_text:
            continue

        seg_start = round(start_ms / 1000.0, 3)
        seg_end = round((start_ms + dur_ms) / 1000.0, 3)
        if segments and segments[-1].text == full_text and abs(segments[-1].start - seg_start) < 0.2:
            continue
        segments.append(
            TranscriptSegment(
                start=seg_start,
                end=max(seg_end, seg_start + 0.2),
                text=full_text,
                words=words,
            )
        )

    # Clamp YouTube json3 rolling-caption end-time overlap across adjacent segments
    for i in range(len(segments) - 1):
        nxt_start = segments[i + 1].start
        if segments[i].end > nxt_start:
            segments[i].end = round(max(segments[i].start + 0.2, nxt_start), 3)
        if segments[i].words:
            last_w = segments[i].words[-1]
            if last_w.end > nxt_start:
                est = min(nxt_start, last_w.start + max(0.22, min(0.85, len(last_w.text) * 0.075 + 0.16)))
                segments[i].words[-1] = TranscriptWord(
                    text=last_w.text,
                    start=last_w.start,
                    end=round(max(last_w.start + 0.08, est), 3),
                )

    return segments


_VTT_TIME_RE = re.compile(
    r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})"
)
_TAG_RE = re.compile(r"<[^>]+>")


def _hms_to_sec(h: str | None, m: str, s: str, ms: str) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_vtt_transcript(vtt_content: str) -> list[TranscriptSegment]:
    """Parse WebVTT/SRT content into deduplicated TranscriptSegments."""
    lines = vtt_content.replace("\r\n", "\n").split("\n")
    segments: list[TranscriptSegment] = []
    i = 0
    while i < len(lines):
        m = _VTT_TIME_RE.search(lines[i])
        if not m:
            i += 1
            continue
        start = _hms_to_sec(m.group(1), m.group(2), m.group(3), m.group(4))
        end = _hms_to_sec(m.group(5), m.group(6), m.group(7), m.group(8))
        i += 1
        text_lines: list[str] = []
        while i < len(lines) and lines[i].strip():
            cleaned = _TAG_RE.sub("", lines[i]).strip()
            if cleaned:
                text_lines.append(cleaned)
            i += 1
        text = re.sub(r"\s+", " ", " ".join(text_lines)).strip()
        if not text:
            continue
        # Deduplicate YouTube rolling captions where next cue repeats previous line
        if segments and text == segments[-1].text:
            segments[-1].end = max(segments[-1].end, end)
            continue
        if segments and text.startswith(segments[-1].text) and (start - segments[-1].start) < 5.0:
            delta = text[len(segments[-1].text) :].strip()
            if delta:
                text = delta
        segments.append(TranscriptSegment(start=round(start, 3), end=round(max(end, start + 0.2), 3), text=text))
    return segments


def probe_video(url: str, ffmpeg_path: str = "ffmpeg") -> ProbeVideoResponse:
    ffmpeg_bin = resolve_binary(ffmpeg_path, "ffmpeg")
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "ffmpeg_location": str(Path(ffmpeg_bin).parent) if Path(ffmpeg_bin).is_file() else None,
    }
    opts = {k: v for k, v in opts.items() if v is not None}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise RuntimeError("yt-dlp failed to retrieve video metadata")

    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    langs = sorted({k for k in list(manual.keys()) + list(auto.keys()) if k != "live_chat"})
    return ProbeVideoResponse(
        youtube_id=str(info.get("id") or ""),
        url=str(info.get("webpage_url") or url),
        title=str(info.get("title") or "Untitled Video"),
        channel=str(info.get("channel") or info.get("uploader") or "Unknown Channel"),
        duration_sec=float(info.get("duration") or 0.0),
        thumbnail_url=str(info.get("thumbnail") or ""),
        has_manual_captions=bool([k for k in manual.keys() if k != "live_chat"]),
        has_auto_captions=bool([k for k in auto.keys() if k != "live_chat"]),
        caption_languages=langs[:25],
        has_heatmap=bool(info.get("heatmap")),
    )


def download_source(
    url: str,
    work_dir: Path,
    *,
    ffmpeg_path: str = "ffmpeg",
    language_preference: str = "auto",
    log_fn: Callable[[str], None] | None = None,
) -> SourceDownloadResult:
    work_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = resolve_binary(ffmpeg_path, "ffmpeg")
    ffmpeg_loc = str(Path(ffmpeg_bin).parent) if Path(ffmpeg_bin).is_file() else None

    def _log(msg: str) -> None:
        if log_fn:
            log_fn(msg)

    # Step 1: Probe metadata first to choose best subtitle language and extract heatmap
    probe_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
    }
    if ffmpeg_loc:
        probe_opts["ffmpeg_location"] = ffmpeg_loc

    with yt_dlp.YoutubeDL(probe_opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise RuntimeError("Failed to fetch YouTube video metadata")

    yt_id = str(info.get("id") or "video")
    title = str(info.get("title") or "Untitled Video")
    channel = str(info.get("channel") or info.get("uploader") or "Unknown Channel")
    duration = float(info.get("duration") or 0.0)
    thumbnail = str(info.get("thumbnail") or "")
    webpage_url = str(info.get("webpage_url") or url)
    heatmap = _parse_heatmap(info)
    lang, is_auto = _select_caption_language(info, language_preference)

    _log(
        f"Metadata loaded: '{title}' ({duration:.0f}s) | "
        f"captions={lang or 'none'} ({'auto' if is_auto else 'manual'}) | heatmap_pts={len(heatmap)}"
    )

    # Step 2: Download video (up to 1080p MP4/H264+AAC preferred) + captions
    out_tmpl = str(work_dir / "source.%(ext)s")
    dl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "outtmpl": out_tmpl,
        "format": (
            "bestvideo[height<=1080][vcodec^=avc1]+bestaudio[acodec^=mp4a]/"
            "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
            "best[height<=1080][ext=mp4]/best[height<=1080]/best"
        ),
        "merge_output_format": "mp4",
        "overwrites": True,
    }
    if ffmpeg_loc:
        dl_opts["ffmpeg_location"] = ffmpeg_loc
    if lang:
        dl_opts["writesubtitles"] = not is_auto
        dl_opts["writeautomaticsub"] = is_auto
        dl_opts["subtitleslangs"] = [lang]
        dl_opts["subtitlesformat"] = "json3/vtt/best"

    _log("Downloading source video and captions via yt-dlp...")
    with yt_dlp.YoutubeDL(dl_opts) as ydl:
        ydl.download([url])

    # Locate downloaded video file
    video_path = work_dir / "source.mp4"
    if not video_path.is_file():
        candidates = [
            p
            for p in work_dir.glob("source.*")
            if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}
        ]
        if not candidates:
            raise RuntimeError("yt-dlp completed but no source video file was created")
        video_path = candidates[0]

    # Parse captions if downloaded
    transcript: list[TranscriptSegment] = []
    caption_source = "none"
    json3_files = sorted(work_dir.glob("source*.json3"))
    vtt_files = sorted(work_dir.glob("source*.vtt"))
    if json3_files:
        try:
            raw_j3 = json.loads(json3_files[0].read_text(encoding="utf-8"))
            transcript = parse_json3_transcript(raw_j3)
            caption_source = f"json3:{lang}"
        except Exception as exc:
            _log(f"Warning: failed to parse json3 subtitles ({exc}); checking VTT fallback")
    if not transcript and vtt_files:
        try:
            transcript = parse_vtt_transcript(vtt_files[0].read_text(encoding="utf-8", errors="ignore"))
            caption_source = f"vtt:{lang}"
        except Exception as exc:
            _log(f"Warning: failed to parse VTT subtitles ({exc})")

    _log(f"Downloaded {video_path.name} | parsed {len(transcript)} transcript segment(s) ({caption_source})")

    return SourceDownloadResult(
        youtube_id=yt_id,
        url=webpage_url,
        title=title,
        channel=channel,
        duration_sec=duration,
        thumbnail_url=thumbnail,
        video_path=video_path,
        transcript=transcript,
        heatmap=heatmap,
        caption_source=caption_source,
    )
