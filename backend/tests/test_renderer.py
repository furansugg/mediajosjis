import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from app.automations.youtube_clipper.renderer import probe_media, render_clip
from app.automations.youtube_clipper.subtitles import build_ass_overlay
from app.config import resolve_binary
from app.models import TranscriptSegment, TranscriptWord, WatermarkConfig


def _create_synthetic_video(target: Path, duration: float = 4.0) -> None:
    ffmpeg_bin = resolve_binary("ffmpeg", "ffmpeg")
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=1280x720:rate=30:duration={duration}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(target),
        ],
        check=True,
    )


def _create_transparent_logo(target: Path) -> None:
    img = Image.new("RGBA", (240, 80), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([(4, 4), (235, 75)], radius=16, fill=(139, 92, 246, 220))
    img.save(target, format="PNG")


def test_render_center_crop_with_subtitles_and_text_watermark(tmp_path: Path):
    src = tmp_path / "source.mp4"
    _create_synthetic_video(src, duration=4.0)

    segs = [
        TranscriptSegment(
            start=0.5,
            end=3.0,
            text="Testing burned in subtitles",
            words=[
                TranscriptWord(text="Testing", start=0.5, end=1.1),
                TranscriptWord(text="burned", start=1.1, end=1.7),
                TranscriptWord(text="in", start=1.7, end=2.1),
                TranscriptWord(text="subtitles", start=2.1, end=3.0),
            ],
        )
    ]
    wm = WatermarkConfig(
        enabled=True,
        type="text",
        text="@mediajosjis",
        position="top_right",
        opacity=0.8,
        font_size=36,
    )
    ass_path = build_ass_overlay(
        segments=segs,
        start_sec=0.5,
        end_sec=3.0,
        output_path=tmp_path / "clip_text_wm.ass",
        subtitle_enabled=True,
        watermark=wm,
    )
    out = tmp_path / "clip_center.mp4"
    info = render_clip(
        source_video_path=src,
        output_video_path=out,
        start_sec=0.5,
        end_sec=3.0,
        crop_mode="center_crop",
        ass_path=ass_path,
        watermark=wm,
    )

    assert out.is_file()
    assert info.width == 1080
    assert info.height == 1920
    assert info.video_codec == "h264"
    assert info.has_audio is True
    assert 2.0 <= info.duration <= 3.1


def test_render_blur_bg_with_png_logo_watermark(tmp_path: Path):
    src = tmp_path / "source.mp4"
    logo = tmp_path / "watermark.png"
    _create_synthetic_video(src, duration=4.0)
    _create_transparent_logo(logo)

    wm = WatermarkConfig(
        enabled=True,
        type="image",
        image_path=str(logo),
        position="bottom_left",
        opacity=0.7,
        scale_pct=20,
    )
    out = tmp_path / "clip_blur_logo.mp4"
    info = render_clip(
        source_video_path=src,
        output_video_path=out,
        start_sec=0.0,
        end_sec=2.5,
        crop_mode="blur_bg",
        bg_animation="retro_grid",
        ass_path=None,
        watermark=wm,
    )

    assert out.is_file()
    assert info.width == 1080
    assert info.height == 1920
    assert info.has_audio is True
    assert 2.0 <= info.duration <= 3.1
    probed = probe_media(out)
    assert probed.width == 1080 and probed.height == 1920


def test_render_blur_bg_static_mode(tmp_path: Path):
    src = tmp_path / "source.mp4"
    _create_synthetic_video(src, duration=3.0)
    out = tmp_path / "clip_blur_static.mp4"
    info = render_clip(
        source_video_path=src,
        output_video_path=out,
        start_sec=0.2,
        end_sec=2.2,
        crop_mode="blur_bg",
        bg_animation="none",
        ass_path=None,
        watermark=None,
    )
    assert out.is_file()
    assert info.width == 1080 and info.height == 1920
    assert 1.8 <= info.duration <= 2.3
