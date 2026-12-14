from __future__ import annotations

from pathlib import Path

from app.models import (
    SourceCreditConfig,
    SourceCreditPosition,
    TranscriptSegment,
    TranscriptWord,
    WatermarkConfig,
    WatermarkPosition,
)


def format_ass_time(seconds: float) -> str:
    sec = max(0.0, float(seconds))
    total_cs = int(round(sec * 100))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def escape_ass_text(text: str) -> str:
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\r\n", r"\N")
        .replace("\n", r"\N")
    )


def _opacity_to_ass_alpha(opacity: float) -> str:
    clamped = max(0.05, min(1.0, float(opacity)))
    alpha = int(round((1.0 - clamped) * 255))
    return f"{alpha:02X}"


def _watermark_position_tags(pos: WatermarkPosition) -> str:
    # Shorts-safe coordinates on 1080x1920 canvas
    mapping: dict[WatermarkPosition, str] = {
        "top_left": r"\an7\pos(48,130)",
        "top_center": r"\an8\pos(540,130)",
        "top_right": r"\an9\pos(1032,130)",
        "bottom_left": r"\an1\pos(48,1570)",
        "bottom_right": r"\an3\pos(910,1570)",
        "center": r"\an5\pos(540,960)",
    }
    return mapping.get(pos, r"\an9\pos(1032,130)")


def _source_credit_position_tags(pos: SourceCreditPosition) -> str:
    # Shorts-safe coordinates on 1080x1920 canvas
    mapping: dict[SourceCreditPosition, str] = {
        "below_video": r"\an8\pos(540,1282)",
        "top_left": r"\an7\pos(48,130)",
        "top_right": r"\an9\pos(1032,130)",
        "bottom_left": r"\an1\pos(48,1570)",
    }
    return mapping.get(pos, r"\an8\pos(540,1282)")


def _collect_clip_words(
    segments: list[TranscriptSegment],
    start_sec: float,
    end_sec: float,
) -> list[TranscriptWord]:
    words: list[TranscriptWord] = []
    clip_dur = max(0.1, end_sec - start_sec)

    for seg in segments:
        if seg.end <= start_sec or seg.start >= end_sec:
            continue
        if seg.words:
            for w in seg.words:
                if w.end <= start_sec or w.start >= end_sec:
                    continue
                rel_start = max(0.0, w.start - start_sec)
                rel_end = min(clip_dur, w.end - start_sec)
                if rel_end <= rel_start:
                    rel_end = min(clip_dur, rel_start + 0.18)
                txt = w.text.strip()
                if txt:
                    words.append(TranscriptWord(text=txt, start=rel_start, end=rel_end))
        else:
            tokens = seg.text.strip().split()
            if not tokens:
                continue
            rel_s = max(0.0, seg.start - start_sec)
            rel_e = min(clip_dur, seg.end - start_sec)
            if rel_e <= rel_s:
                rel_e = min(clip_dur, rel_s + 0.5)
            step = (rel_e - rel_s) / len(tokens)
            for idx, tok in enumerate(tokens):
                words.append(
                    TranscriptWord(
                        text=tok,
                        start=rel_s + idx * step,
                        end=rel_s + (idx + 1) * step,
                    )
                )

    words.sort(key=lambda w: w.start)
    # Clamp overlapping rolling json3 word ends so active-word highlights never bleed into the next word
    for idx in range(len(words) - 1):
        nxt_s = words[idx + 1].start
        if words[idx].end > nxt_s:
            words[idx] = TranscriptWord(
                text=words[idx].text,
                start=words[idx].start,
                end=max(words[idx].start + 0.06, nxt_s),
            )
    return words


def _group_words_into_phrases(
    words: list[TranscriptWord],
    max_words: int = 4,
    max_chars: int = 24,
    max_gap: float = 0.85,
) -> list[list[TranscriptWord]]:
    phrases: list[list[TranscriptWord]] = []
    cur: list[TranscriptWord] = []
    cur_chars = 0

    for w in words:
        w_len = len(w.text)
        gap = (w.start - cur[-1].end) if cur else 0.0
        if cur and (len(cur) >= max_words or cur_chars + w_len + 1 > max_chars or gap > max_gap):
            phrases.append(cur)
            cur = []
            cur_chars = 0
        cur.append(w)
        cur_chars += w_len + 1

    if cur:
        phrases.append(cur)
    return phrases


def build_ass_overlay(
    *,
    segments: list[TranscriptSegment],
    start_sec: float,
    end_sec: float,
    output_path: Path,
    subtitle_enabled: bool = True,
    subtitle_font: str = "DejaVu Sans",
    watermark: WatermarkConfig | None = None,
    source_credit: SourceCreditConfig | None = None,
    source_channel: str = "",
) -> Path | None:
    """Generate a single 1080x1920 .ass overlay for Shorts subtitles, text watermark, and source channel credit."""
    clip_dur = max(0.1, end_sec - start_sec)
    has_text_watermark = bool(
        watermark and watermark.enabled and watermark.type == "text" and watermark.text.strip()
    )
    credit_name = (
        (source_credit.text.strip() or source_channel.strip())
        if (source_credit and source_credit.enabled)
        else ""
    )
    has_source_credit = bool(source_credit and source_credit.enabled and credit_name)
    clip_words = _collect_clip_words(segments, start_sec, end_sec) if subtitle_enabled else []
    has_subtitles = bool(subtitle_enabled and clip_words)

    if not has_subtitles and not has_text_watermark and not has_source_credit:
        return None

    wm_alpha = _opacity_to_ass_alpha(watermark.opacity) if has_text_watermark and watermark else "40"
    wm_outline_alpha = _opacity_to_ass_alpha(
        min(1.0, (watermark.opacity if watermark else 0.75) * 0.85)
    )
    wm_font_size = watermark.font_size if watermark else 36

    sc_alpha = _opacity_to_ass_alpha(source_credit.opacity) if has_source_credit and source_credit else "26"
    sc_outline_alpha = _opacity_to_ass_alpha(
        min(1.0, (source_credit.opacity if source_credit else 0.85) * 0.85)
    )
    sc_font_size = source_credit.font_size if source_credit else 30

    font_name = (subtitle_font or "DejaVu Sans").replace(",", "")

    header = f"""[Script Info]
Title: MediaJosJis Shorts Overlay
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font_name},66,&H00FFFFFF,&H0000E5FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,5,2,2,72,72,360,1
Style: Watermark,{font_name},{wm_font_size},&H{wm_alpha}FFFFFF,&H{wm_alpha}FFFFFF,&H{wm_outline_alpha}000000,&H{wm_outline_alpha}000000,-1,0,0,0,100,100,0,0,1,3,1,9,48,48,130,1
Style: SourceCredit,{font_name},{sc_font_size},&H{sc_alpha}FCFAF8,&H{sc_alpha}FCFAF8,&H{sc_outline_alpha}000000,&H{sc_outline_alpha}000000,-1,0,0,0,100,100,0,0,1,2.5,1,8,48,48,130,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events: list[str] = []

    if has_subtitles:
        phrases = _group_words_into_phrases(clip_words)
        for p_idx, phrase in enumerate(phrases):
            next_phrase_start = phrases[p_idx + 1][0].start if p_idx + 1 < len(phrases) else clip_dur
            for w_idx, active_word in enumerate(phrase):
                w_start = active_word.start
                if w_idx + 1 < len(phrase):
                    w_end = max(w_start + 0.08, phrase[w_idx + 1].start)
                else:
                    w_end = min(next_phrase_start, max(active_word.end, w_start + 0.25))
                w_end = min(clip_dur, max(w_end, w_start + 0.06))

                styled_tokens: list[str] = []
                for idx2, token in enumerate(phrase):
                    escaped = escape_ass_text(token.text)
                    if idx2 == w_idx:
                        # Active spoken word highlighted in vibrant Shorts gold/yellow
                        styled_tokens.append(r"{\c&H0000E5FF&\fscx108\fscy108}" + escaped + r"{\c&H00FFFFFF&\fscx100\fscy100}")
                    else:
                        styled_tokens.append(escaped)
                line_text = " ".join(styled_tokens)
                events.append(
                    f"Dialogue: 1,{format_ass_time(w_start)},{format_ass_time(w_end)},Caption,,0,0,0,,{line_text}"
                )

    if has_text_watermark and watermark:
        pos_tag = _watermark_position_tags(watermark.position)
        wm_text = escape_ass_text(watermark.text.strip())
        events.append(
            f"Dialogue: 2,{format_ass_time(0.0)},{format_ass_time(clip_dur)},Watermark,,0,0,0,,{{{pos_tag}}}{wm_text}"
        )

    if has_source_credit and source_credit:
        sc_pos_tag = _source_credit_position_tags(source_credit.position)
        prefix = source_credit.prefix.strip()
        escaped_name = escape_ass_text(credit_name)
        if prefix:
            escaped_prefix = escape_ass_text(prefix)
            # Subtle retro cyan-slate prefix + crisp bright channel name (ASS BGR color format)
            label = (
                f"{{{sc_pos_tag}}}"
                f"{{\\b0\\c&H00FDE6BA&}}{escaped_prefix} "
                f"{{\\b1\\c&H00FCFAF8&}}{escaped_name}"
            )
        else:
            label = f"{{{sc_pos_tag}}}{escaped_name}"
        events.append(
            f"Dialogue: 2,{format_ass_time(0.0)},{format_ass_time(clip_dur)},SourceCredit,,0,0,0,,{label}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_path
