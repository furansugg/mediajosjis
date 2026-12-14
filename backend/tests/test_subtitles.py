from pathlib import Path

from app.automations.youtube_clipper.downloader import (
    parse_json3_transcript,
    parse_vtt_transcript,
)
from app.automations.youtube_clipper.subtitles import build_ass_overlay, format_ass_time
from app.models import TranscriptSegment, TranscriptWord, WatermarkConfig


def test_format_ass_time():
    assert format_ass_time(0) == "0:00:00.00"
    assert format_ass_time(65.43) == "0:01:05.43"
    assert format_ass_time(3661.5) == "1:01:01.50"


def test_parse_json3_word_level():
    raw = {
        "events": [
            {
                "tStartMs": 1000,
                "dDurationMs": 2000,
                "segs": [
                    {"utf8": "Halo", "tOffsetMs": 0},
                    {"utf8": " dunia", "tOffsetMs": 600},
                    {"utf8": " otomatis", "tOffsetMs": 1200},
                ],
            }
        ]
    }
    segs = parse_json3_transcript(raw)
    assert len(segs) == 1
    assert segs[0].text == "Halo dunia otomatis"
    assert len(segs[0].words) == 3
    assert segs[0].words[1].text == "dunia"
    assert segs[0].words[1].start == 1.6


def test_parse_vtt_deduplication():
    vtt = """WEBVTT

00:00:01.000 --> 00:00:03.000
<c>Selamat malam</c>

00:00:03.000 --> 00:00:05.000
Selamat malam semuanya
"""
    segs = parse_vtt_transcript(vtt)
    assert len(segs) == 2
    assert segs[0].text == "Selamat malam"
    assert segs[1].text == "semuanya"


def test_build_ass_overlay_subtitles_and_text_watermark(tmp_path: Path):
    segs = [
        TranscriptSegment(
            start=10.0,
            end=13.5,
            text="Ini momen paling penting banget",
            words=[
                TranscriptWord(text="Ini", start=10.0, end=10.5),
                TranscriptWord(text="momen", start=10.5, end=11.2),
                TranscriptWord(text="paling", start=11.2, end=11.9),
                TranscriptWord(text="penting", start=11.9, end=12.6),
                TranscriptWord(text="banget", start=12.6, end=13.4),
            ],
        )
    ]
    wm = WatermarkConfig(
        enabled=True,
        type="text",
        text="@mediajosjis",
        position="top_right",
        opacity=0.75,
        font_size=40,
    )
    ass_file = build_ass_overlay(
        segments=segs,
        start_sec=10.0,
        end_sec=14.0,
        output_path=tmp_path / "clip.ass",
        subtitle_enabled=True,
        subtitle_font="DejaVu Sans",
        watermark=wm,
    )
    assert ass_file is not None and ass_file.is_file()
    content = ass_file.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in content
    assert "PlayResY: 1920" in content
    assert "Style: Caption,DejaVu Sans" in content
    assert "Style: Watermark,DejaVu Sans,40" in content
    assert "@mediajosjis" in content
    assert r"\c&H0000E5FF&" in content


def test_build_ass_overlay_text_watermark_without_subtitles(tmp_path: Path):
    wm = WatermarkConfig(enabled=True, type="text", text="MEDIAJOSJIS", position="bottom_left", opacity=0.6)
    ass_file = build_ass_overlay(
        segments=[],
        start_sec=0.0,
        end_sec=5.0,
        output_path=tmp_path / "wm_only.ass",
        subtitle_enabled=False,
        watermark=wm,
    )
    assert ass_file is not None
    content = ass_file.read_text(encoding="utf-8")
    assert "MEDIAJOSJIS" in content
    assert "Dialogue: 2," in content
    assert "Dialogue: 1," not in content


def test_build_ass_overlay_source_channel_credit(tmp_path: Path):
    from app.models import SourceCreditConfig

    sc = SourceCreditConfig(enabled=True, prefix="Source:", text="", position="below_video")
    ass_file = build_ass_overlay(
        segments=[],
        start_sec=0.0,
        end_sec=10.0,
        output_path=tmp_path / "credit_only.ass",
        subtitle_enabled=False,
        source_credit=sc,
        source_channel="Fajrul Fx",
    )
    assert ass_file is not None
    content = ass_file.read_text(encoding="utf-8")
    assert "Style: SourceCredit," in content
    assert "Source:" in content
    assert "Fajrul Fx" in content
    assert r"\pos(540,1282)" in content
