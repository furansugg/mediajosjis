from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw

from app.config import resolve_binary
from app.models import BgAnimation, CropMode, WatermarkConfig, WatermarkPosition


@dataclass
class MediaProbeInfo:
    width: int
    height: int
    duration: float
    has_audio: bool
    video_codec: str


def probe_media(media_path: Path, ffprobe_path: str = "ffprobe") -> MediaProbeInfo:
    ffprobe_bin = resolve_binary(ffprobe_path, "ffprobe")
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_stream:
        raise RuntimeError(f"No video stream found in {media_path}")
    duration = float(data.get("format", {}).get("duration") or v_stream.get("duration") or 0.0)
    return MediaProbeInfo(
        width=int(v_stream.get("width") or 0),
        height=int(v_stream.get("height") or 0),
        duration=duration,
        has_audio=a_stream is not None,
        video_codec=str(v_stream.get("codec_name") or ""),
    )


def _image_overlay_coords(pos: WatermarkPosition) -> str:
    # Shorts-safe overlay coordinates on 1080x1920 output
    mapping: dict[WatermarkPosition, str] = {
        "top_left": "48:130",
        "top_center": "(W-w)/2:130",
        "top_right": "W-w-48:130",
        "bottom_left": "48:H-h-340",
        "bottom_right": "W-w-150:H-h-340",
        "center": "(W-w)/2:(H-h)/2",
    }
    return mapping.get(pos, "W-w-48:130")


def _resolve_watermark_image(
    watermark: WatermarkConfig | None,
    default_image_path: Path | None,
) -> Path | None:
    if not watermark or not watermark.enabled or watermark.type != "image":
        return None
    if watermark.image_path:
        p = Path(watermark.image_path)
        if p.is_file():
            return p
    if default_image_path and default_image_path.is_file():
        return default_image_path
    return None


def _ensure_retro_grid_asset(target_dir: Path) -> Path:
    """Generate a seamless 1080x1920 transparent RGBA retro hairline grid (120x120 cells = exact 9x16 tiling)."""
    grid_path = target_dir / "_retro_grid_1080x1920.png"
    if grid_path.is_file():
        return grid_path
    grid_path.parent.mkdir(parents=True, exist_ok=True)

    w, h = 1080, 1920
    cell = 120  # Divides both 1080 (9 cols) and 1920 (16 rows) evenly for zero-seam infinite scroll
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Delicate hairline retro cyan-white grid lines (thin, airy, non-intrusive)
    line_color = (186, 230, 253, 56)  # ~22% opacity
    accent_color = (224, 242, 254, 105)  # subtle retro '+' intersection ticks

    for x in range(0, w, cell):
        draw.line([(x, 0), (x, h)], fill=line_color, width=2)
    for y in range(0, h, cell):
        draw.line([(0, y), (w, y)], fill=line_color, width=2)

    # Tiny retro crosshair ticks at grid intersections
    tick = 7
    for x in range(0, w, cell):
        for y in range(0, h, cell):
            draw.line([(max(0, x - tick), y), (min(w - 1, x + tick), y)], fill=accent_color, width=2)
            draw.line([(x, max(0, y - tick)), (x, min(h - 1, y + tick))], fill=accent_color, width=2)

    img.save(grid_path, format="PNG")
    return grid_path


def render_clip(
    *,
    source_video_path: Path,
    output_video_path: Path,
    start_sec: float,
    end_sec: float,
    crop_mode: CropMode = "center_crop",
    bg_animation: BgAnimation = "retro_grid",
    ass_path: Path | None = None,
    watermark: WatermarkConfig | None = None,
    default_watermark_image_path: Path | None = None,
    ffmpeg_path: str = "ffmpeg",
    ffprobe_path: str = "ffprobe",
    log_fn: Callable[[str], None] | None = None,
) -> MediaProbeInfo:
    """Render a 1080x1920 vertical Shorts MP4 with fast low-res blur_bg, optional moving Retro Grid, PNG watermark, and .ass subtitles."""
    ffmpeg_bin = resolve_binary(ffmpeg_path, "ffmpeg")
    duration = max(0.5, float(end_sec) - float(start_sec))
    output_video_path.parent.mkdir(parents=True, exist_ok=True)

    src_info = probe_media(source_video_path, ffprobe_path=ffprobe_path)
    wm_img = _resolve_watermark_image(watermark, default_watermark_image_path)

    safe_start = max(0.0, float(start_sec))
    # Two-stage hybrid seek: fast coarse input seek bounded by input -t, then frame-accurate trim before scaling/blur
    coarse_seek = max(0.0, safe_start - 2.0)
    fine_seek = safe_start - coarse_seek
    input_read_dur = fine_seek + duration + 1.0

    use_retro_grid = crop_mode == "blur_bg" and bg_animation == "retro_grid"
    grid_img = _ensure_retro_grid_asset(output_video_path.parent) if use_retro_grid else None

    cmd: list[str] = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
    ]
    if coarse_seek > 0.0:
        cmd.extend(["-ss", f"{coarse_seek:.3f}"])
    cmd.extend(["-t", f"{input_read_dur:.3f}", "-i", str(source_video_path.resolve())])

    next_input_idx = 1
    grid_input_idx: int | None = None
    if grid_img:
        cmd.extend(
            [
                "-loop",
                "1",
                "-framerate",
                "30",
                "-t",
                f"{duration:.3f}",
                "-i",
                str(grid_img.resolve()),
            ]
        )
        grid_input_idx = next_input_idx
        next_input_idx += 1

    wm_input_idx: int | None = None
    if wm_img:
        cmd.extend(["-i", str(wm_img.resolve())])
        wm_input_idx = next_input_idx
        next_input_idx += 1

    filters: list[str] = [
        f"[0:v]trim=start={fine_seek:.3f}:duration={duration:.3f},setpts=PTS-STARTPTS,fps=30[vtrim]"
    ]

    if src_info.has_audio:
        fade_in = min(0.08, duration * 0.12)
        fade_out = min(0.18, duration * 0.18)
        fade_out_start = max(0.0, duration - fade_out)
        filters.append(
            f"[0:a:0]atrim=start={fine_seek:.3f}:duration={duration:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={fade_in:.3f},afade=t=out:st={fade_out_start:.3f}:d={fade_out:.3f}[aout]"
        )

    if crop_mode == "blur_bg":
        if use_retro_grid and grid_input_idx is not None:
            # Fast low-res blur + vignette at 270x480 (~5-10x faster on CPU), overlaid with seamless scrolling hairline retro grid
            filters.append(
                "[vtrim]split[bg][fg];"
                "[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
                "boxblur=8:2,eq=brightness=-0.08:contrast=1.06:saturation=1.16,"
                "vignette=PI/3.4,scale=1080:1920:flags=bilinear,setsar=1[bgraw];"
                f"[{grid_input_idx}:v]format=rgba,scroll=vertical=-0.00065:horizontal=0.00045[grid];"
                "[bgraw][grid]overlay=0:0:format=auto:shortest=1[bgb];"
                "[fg]scale=1040:-2:force_original_aspect_ratio=decrease,format=rgba,"
                "pad=iw+4:ih+4:2:2:color=0xBAE6FD@0.40,"
                "pad=iw+12:ih+12:6:6:color=black@0.48,setsar=1[fgs];"
                "[bgb][fgs]overlay=(W-w)/2:(H-h)/2:format=auto[vbase]"
            )
        else:
            filters.append(
                "[vtrim]split[bg][fg];"
                "[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
                "boxblur=8:2,eq=brightness=-0.06:saturation=1.08,"
                "vignette=PI/3.5,scale=1080:1920:flags=bilinear,setsar=1[bgb];"
                "[fg]scale=1044:-2:force_original_aspect_ratio=decrease,format=rgba,"
                "pad=iw+12:ih+12:6:6:color=black@0.45,setsar=1[fgs];"
                "[bgb][fgs]overlay=(W-w)/2:(H-h)/2:format=auto[vbase]"
            )
    else:
        filters.append(
            "[vtrim]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[vbase]"
        )

    current_label = "vbase"

    if wm_img and watermark and wm_input_idx is not None:
        wm_width = max(54, min(540, int(round(1080 * (watermark.scale_pct / 100.0)))))
        opacity = max(0.1, min(1.0, float(watermark.opacity)))
        coords = _image_overlay_coords(watermark.position)
        filters.append(
            f"[{wm_input_idx}:v]scale={wm_width}:-1,format=rgba,colorchannelmixer=aa={opacity:.2f}[wm_scaled];"
            f"[{current_label}][wm_scaled]overlay={coords}:format=auto[vwm]"
        )
        current_label = "vwm"

    if ass_path and ass_path.is_file():
        # Execute FFmpeg with cwd=ass_path.parent and use relative filename to avoid Windows C:\ escaping bugs
        rel_ass = ass_path.name.replace("'", r"\'")
        filters.append(f"[{current_label}]ass='{rel_ass}'[vout]")
        current_label = "vout"

    filter_complex = ";".join(filters)
    cmd.extend(["-filter_complex", filter_complex, "-map", f"[{current_label}]"])

    if src_info.has_audio:
        cmd.extend(["-map", "[aout]", "-c:a", "aac", "-b:a", "128k", "-ar", "44100"])
    else:
        cmd.append("-an")

    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(output_video_path.resolve()),
        ]
    )

    if log_fn:
        anim_tag = f"+{bg_animation}" if crop_mode == "blur_bg" else ""
        log_fn(
            f"Rendering {output_video_path.name} ({duration:.1f}s, {crop_mode}{anim_tag}, "
            f"ass={'yes' if ass_path else 'no'}, wm_img={'yes' if wm_img else 'no'})"
        )

    run_cwd = str(ass_path.parent.resolve()) if (ass_path and ass_path.is_file()) else str(output_video_path.parent.resolve())
    proc = subprocess.run(cmd, cwd=run_cwd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Unknown FFmpeg error").strip()
        raise RuntimeError(f"FFmpeg render failed (code {proc.returncode}): {err[-600:]}")

    return probe_media(output_video_path, ffprobe_path=ffprobe_path)
