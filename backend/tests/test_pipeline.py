import subprocess
from pathlib import Path

import pytest

from app.automations.youtube_clipper import pipeline as pipeline_mod
from app.automations.youtube_clipper.downloader import SourceDownloadResult
from app.automations.youtube_clipper.pipeline import rerender_single_clip, upload_single_clip
from app.config import EnvSettings, resolve_binary
from app.models import ClipJobConfig, HeatmapPoint, TranscriptSegment, WatermarkConfig
from app.runtime import build_runtime
from app.uploaders.base import UploadOptions


def _make_fake_source(work_dir: Path) -> SourceDownloadResult:
    work_dir.mkdir(parents=True, exist_ok=True)
    video_path = work_dir / "source.mp4"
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
            "testsrc2=size=1280x720:rate=30:duration=6",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=520:duration=6",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(video_path),
        ],
        check=True,
    )
    return SourceDownloadResult(
        youtube_id="demoYT12345",
        url="https://www.youtube.com/watch?v=demoYT12345",
        title="Synthetic Test Video",
        channel="MediaJosJis Lab",
        duration_sec=6.0,
        thumbnail_url="https://example.com/thumb.jpg",
        video_path=video_path,
        transcript=[
            TranscriptSegment(start=0.5, end=3.0, text="Clip pertama mulai di sini"),
            TranscriptSegment(start=3.2, end=5.5, text="Clip kedua lanjut ke sini"),
        ],
        heatmap=[HeatmapPoint(start_time=1.0, end_time=3.0, value=0.95)],
        caption_source="json3:id",
    )


@pytest.mark.asyncio
async def test_pipeline_semi_auto_rerender_and_dry_run_upload(tmp_path: Path, monkeypatch):
    cfg_env = EnvSettings(data_dir=str(tmp_path / "data"))
    rt = build_runtime(cfg_env)

    monkeypatch.setattr(
        pipeline_mod,
        "download_source",
        lambda url, work_dir, **kwargs: _make_fake_source(work_dir),
    )

    job_cfg = ClipJobConfig(
        url="https://www.youtube.com/watch?v=demoYT12345",
        clip_count=1,
        min_duration=5,
        max_duration=10,
        crop_mode="center_crop",
        subtitle_enabled=True,
        watermark=WatermarkConfig(enabled=True, type="text", text="@testwm", position="top_left"),
        use_ai=False,
        mode="semi_auto",
        dry_run=True,
    )

    job_id = rt.db.create_job("youtube_clipper", "semi_auto", job_cfg.model_dump())
    await rt.runner.execute_job(job_id)

    detail = rt.db.get_job_detail(job_id)
    assert detail is not None
    assert detail.status == "waiting_review"
    assert len(detail.clips) == 1
    clip = detail.clips[0]
    assert clip.status == "ready"
    assert clip.output_path and Path(clip.output_path).is_file()

    # Update crop & re-render
    rt.db.update_clip(clip.id, crop_mode="blur_bg", title="Updated Shorts Title")
    rerendered = await rerender_single_clip(rt.db, clip.id)
    assert rerendered.status == "ready"
    assert rerendered.crop_mode == "blur_bg"
    assert rerendered.title == "Updated Shorts Title"

    # Dry-run upload
    uploaded_clip, res = await upload_single_clip(
        rt.db,
        clip.id,
        options=UploadOptions(privacy_status="private", dry_run=True),
        uploader=rt.uploader,
    )
    assert uploaded_clip.status == "uploaded"
    assert res.dry_run is True
    assert uploaded_clip.youtube_url and "youtube.com/shorts/dryrun_" in uploaded_clip.youtube_url
    rt.db.close()


@pytest.mark.asyncio
async def test_pipeline_autopilot_dry_run(tmp_path: Path, monkeypatch):
    cfg_env = EnvSettings(data_dir=str(tmp_path / "data"))
    rt = build_runtime(cfg_env)

    monkeypatch.setattr(
        pipeline_mod,
        "download_source",
        lambda url, work_dir, **kwargs: _make_fake_source(work_dir),
    )

    job_cfg = ClipJobConfig(
        url="https://www.youtube.com/watch?v=demoYT12345",
        clip_count=1,
        min_duration=5,
        max_duration=10,
        crop_mode="blur_bg",
        subtitle_enabled=True,
        use_ai=False,
        mode="autopilot",
        privacy_status="private",
        dry_run=True,
    )
    job_id = rt.db.create_job("youtube_clipper", "autopilot", job_cfg.model_dump())
    await rt.runner.execute_job(job_id)

    detail = rt.db.get_job_detail(job_id)
    assert detail is not None
    assert detail.status == "completed"
    assert detail.uploaded_count == 1
    assert detail.clips[0].status == "uploaded"
    rt.db.close()
