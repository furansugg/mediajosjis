from __future__ import annotations

import asyncio
from pathlib import Path

from app.automations.base import BaseAutomation
from app.automations.youtube_clipper.analyzer import analyze_highlights
from app.automations.youtube_clipper.boundary_optimizer import (
    BoundaryOptimizationResult,
    optimize_clip_boundaries,
)
from app.automations.youtube_clipper.downloader import SourceDownloadResult, download_source
from app.automations.youtube_clipper.renderer import render_clip
from app.automations.youtube_clipper.subtitles import build_ass_overlay
from app.core.engine import JobContext
from app.database import Database
from app.models import (
    ClipDTO,
    ClipJobConfig,
    HeatmapPoint,
    SourceCreditConfig,
    TranscriptSegment,
    WatermarkConfig,
)
from app.uploaders.base import BaseUploader, UploadOptions, UploadResult
from app.uploaders.youtube import YouTubeUploader


async def render_clip_artifact(
    db: Database,
    clip: ClipDTO,
    *,
    source_video_path: Path,
    transcript: list[TranscriptSegment],
    source_channel: str = "",
    log_fn=None,
) -> ClipDTO:
    """Build .ass overlay (subtitles + text watermark + source channel credit) and render 9:16 MP4 for one clip."""
    rt = db.get_runtime_settings()
    job_dir = db.env.media_dir / clip.job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    ass_target = job_dir / f"clip_{clip.clip_index:02d}_{clip.id}.ass"
    mp4_target = job_dir / f"clip_{clip.clip_index:02d}_{clip.id}.mp4"

    db.update_clip(clip.id, status="rendering", error=None)
    try:
        ass_path = build_ass_overlay(
            segments=transcript,
            start_sec=clip.start_sec,
            end_sec=clip.end_sec,
            output_path=ass_target,
            subtitle_enabled=clip.subtitle_enabled,
            subtitle_font=rt.subtitle_font,
            watermark=clip.watermark,
            source_credit=clip.source_credit,
            source_channel=source_channel,
        )
        await asyncio.to_thread(
            render_clip,
            source_video_path=source_video_path,
            output_video_path=mp4_target,
            start_sec=clip.start_sec,
            end_sec=clip.end_sec,
            crop_mode=clip.crop_mode,
            bg_animation=clip.bg_animation,
            ass_path=ass_path,
            watermark=clip.watermark,
            default_watermark_image_path=db.env.default_watermark_image_path,
            ffmpeg_path=rt.ffmpeg_path,
            ffprobe_path=rt.ffprobe_path,
            log_fn=log_fn,
        )
        updated = db.update_clip(
            clip.id,
            status="ready",
            output_path=str(mp4_target),
            subtitle_path=str(ass_path) if ass_path else None,
            error=None,
        )
        assert updated is not None
        return updated
    except Exception as exc:
        db.update_clip(clip.id, status="failed", error=str(exc))
        raise


async def rerender_single_clip(db: Database, clip_id: str) -> ClipDTO:
    clip = db.get_clip(clip_id)
    if not clip:
        raise ValueError(f"Clip not found: {clip_id}")
    src = db.get_source_video_full(clip.job_id)
    if not src or not src.get("video_path") or not Path(src["video_path"]).is_file():
        raise FileNotFoundError("Source video file is missing for this job; cannot re-render.")
    transcript = [TranscriptSegment.model_validate(s) for s in src.get("transcript", [])]
    return await render_clip_artifact(
        db,
        clip,
        source_video_path=Path(src["video_path"]),
        transcript=transcript,
        source_channel=str(src.get("channel") or ""),
    )


async def smart_snap_single_clip(
    db: Database,
    clip_id: str,
    *,
    start_sec: float | None = None,
    end_sec: float | None = None,
) -> tuple[ClipDTO, BoundaryOptimizationResult]:
    """Snap a clip's start/end boundaries to the nearest clean sentence/pause/audio silence."""
    clip = db.get_clip(clip_id)
    if not clip:
        raise ValueError(f"Clip not found: {clip_id}")
    src = db.get_source_video_full(clip.job_id)
    if not src:
        raise FileNotFoundError("Source video metadata missing for this clip")

    rt = db.get_runtime_settings()
    transcript = [TranscriptSegment.model_validate(s) for s in src.get("transcript", [])]
    video_path = Path(src["video_path"]) if src.get("video_path") else None
    target_start = clip.start_sec if start_sec is None else float(start_sec)
    target_end = clip.end_sec if end_sec is None else float(end_sec)
    video_dur = float(src.get("duration_sec") or max(target_end, 1.0))

    res = await asyncio.to_thread(
        optimize_clip_boundaries,
        start_sec=target_start,
        end_sec=target_end,
        video_duration=video_dur,
        min_duration=3.0,
        max_duration=180.0,
        transcript=transcript,
        media_path=video_path,
        ffmpeg_path=rt.ffmpeg_path,
        use_audio_silence=bool(video_path and video_path.is_file()),
    )
    updated = db.update_clip(clip.id, start_sec=res.start_sec, end_sec=res.end_sec)
    assert updated is not None
    return updated, res


async def upload_single_clip(
    db: Database,
    clip_id: str,
    *,
    options: UploadOptions,
    uploader: BaseUploader | None = None,
    log_fn=None,
) -> tuple[ClipDTO, UploadResult]:
    clip = db.get_clip(clip_id)
    if not clip:
        raise ValueError(f"Clip not found: {clip_id}")
    if not clip.output_path or not Path(clip.output_path).is_file():
        raise FileNotFoundError("Clip has not been rendered yet.")

    yt_uploader = uploader or YouTubeUploader(db.env)
    db.update_clip(clip.id, status="uploading", upload_privacy=options.privacy_status, error=None)

    def _on_progress(pct: int) -> None:
        if log_fn and pct in (25, 50, 75, 100):
            log_fn(f"Upload clip #{clip.clip_index} progress: {pct}%")

    try:
        result = await asyncio.to_thread(yt_uploader.upload, clip, options, _on_progress)
        updated = db.update_clip(
            clip.id,
            status="uploaded",
            youtube_video_id=result.video_id,
            youtube_url=result.url,
            upload_privacy=result.privacy_status,
            error=None,
        )
        assert updated is not None
        return updated, result
    except Exception as exc:
        db.update_clip(clip.id, status="failed", error=str(exc))
        raise


class YouTubeClipperAutomation(BaseAutomation):
    name = "youtube_clipper"
    title = "YouTube Auto-Clipper & Shorts Uploader"
    description = (
        "Downloads a YouTube video, picks viral clips via local 9router AI, "
        "renders 9:16 vertical videos with burned-in subtitles & watermark, "
        "and uploads to YouTube Shorts."
    )

    def __init__(self, uploader: BaseUploader | None = None) -> None:
        self._uploader = uploader

    async def run(self, ctx: JobContext) -> str:
        cfg = ClipJobConfig.model_validate(ctx.config)

        # Merge default watermark from runtime settings if job didn't specify one explicitly
        watermark: WatermarkConfig = cfg.watermark
        if not watermark.enabled and watermark.type == "none" and ctx.settings.default_watermark.enabled:
            # Respect explicit watermark config passed in job; only fallback when caller omitted it completely
            pass

        # ---------------- STAGE 1: FETCH VIDEO & TRANSCRIPT (OR REUSE CACHED JOB) ----------------
        ctx.check_cancelled()
        ctx.set_progress(5, "fetching")
        if cfg.reuse_source_job_id:
            cached = ctx.db.get_source_video_full(cfg.reuse_source_job_id)
            if not cached or not cached.get("video_path") or not Path(cached["video_path"]).is_file():
                raise FileNotFoundError(
                    f"Cannot reuse job '{cfg.reuse_source_job_id}': cached source.mp4 not found on disk."
                )
            ctx.log(
                "fetching",
                f"Reusing cached video & transcript from job '{cfg.reuse_source_job_id}' (skipping YouTube download)",
            )
            dl = SourceDownloadResult(
                youtube_id=str(cached["youtube_id"]),
                url=str(cached["url"]),
                title=str(cached["title"]),
                channel=str(cached["channel"]),
                duration_sec=float(cached["duration_sec"]),
                thumbnail_url=str(cached["thumbnail_url"]),
                video_path=Path(cached["video_path"]),
                transcript=[TranscriptSegment.model_validate(s) for s in cached.get("transcript", [])],
                heatmap=[HeatmapPoint.model_validate(h) for h in cached.get("heatmap", [])],
                caption_source=f"cached:{cfg.reuse_source_job_id}",
            )
        else:
            ctx.log("fetching", f"Fetching YouTube source: {cfg.url}")
            dl = await asyncio.to_thread(
                download_source,
                cfg.url,
                ctx.work_dir,
                ffmpeg_path=ctx.settings.ffmpeg_path,
                language_preference=cfg.language_preference,
                log_fn=lambda msg: ctx.log("fetching", msg),
            )

        source_video_id = ctx.db.save_source_video(
            ctx.job_id,
            youtube_id=dl.youtube_id,
            url=dl.url,
            title=dl.title,
            channel=dl.channel,
            duration_sec=dl.duration_sec,
            thumbnail_url=dl.thumbnail_url,
            video_path=str(dl.video_path),
            transcript=[s.model_dump() for s in dl.transcript],
            heatmap=[h.model_dump() for h in dl.heatmap],
        )
        ctx.set_progress(28, "analyzing")

        # ---------------- STAGE 2: AI HIGHLIGHT ANALYSIS ----------------
        ctx.check_cancelled()
        suggestions, selector_used = await analyze_highlights(
            video_title=dl.title,
            video_duration=dl.duration_sec,
            transcript=dl.transcript,
            heatmap=dl.heatmap,
            config=cfg,
            settings=ctx.settings,
            source_video_path=dl.video_path,
            log_fn=lambda msg: ctx.log("analyzing", msg),
        )
        if not suggestions:
            raise RuntimeError("No highlight clip candidates could be produced for this video.")

        created_clips: list[ClipDTO] = []
        resolved_credit: SourceCreditConfig = cfg.source_credit.model_copy(
            update={"text": cfg.source_credit.text.strip() or dl.channel}
        )
        for idx, sug in enumerate(suggestions, start=1):
            desc = sug.description
            if resolved_credit.enabled and resolved_credit.include_in_description and resolved_credit.text:
                credit_line = (
                    f"{resolved_credit.prefix} {resolved_credit.text}".strip()
                    if resolved_credit.prefix
                    else resolved_credit.text
                )
                if resolved_credit.text.lower() not in desc.lower():
                    desc = f"{desc}\n\n{credit_line}".strip()
            clip = ctx.db.create_clip(
                job_id=ctx.job_id,
                source_video_id=source_video_id,
                clip_index=idx,
                start_sec=sug.start_sec,
                end_sec=sug.end_sec,
                title=sug.title,
                description=desc,
                hashtags=sug.hashtags,
                viral_score=sug.viral_score,
                hook_reason=sug.hook_reason,
                crop_mode=cfg.crop_mode,
                bg_animation=cfg.bg_animation,
                subtitle_enabled=cfg.subtitle_enabled,
                watermark=watermark,
                source_credit=resolved_credit,
                upload_privacy=cfg.privacy_status,
            )
            created_clips.append(clip)
        ctx.notify_clips_updated()
        ctx.log("analyzing", f"Created {len(created_clips)} clip candidate(s) via {selector_used}")

        # ---------------- STAGE 3: RENDER 9:16 + SUBTITLES + WATERMARK ----------------
        total = len(created_clips)
        rendered_clips: list[ClipDTO] = []
        for idx, clip in enumerate(created_clips, start=1):
            ctx.check_cancelled()
            pct = 35 + int(((idx - 1) / max(1, total)) * 45)
            ctx.set_progress(pct, "rendering")
            ctx.log(
                "rendering",
                f"Rendering clip {idx}/{total}: '{clip.title}' ({clip.start_sec:.1f}s - {clip.end_sec:.1f}s)",
            )
            rendered = await render_clip_artifact(
                ctx.db,
                clip,
                source_video_path=dl.video_path,
                transcript=dl.transcript,
                source_channel=dl.channel,
                log_fn=lambda msg: ctx.log("rendering", msg),
            )
            rendered_clips.append(rendered)
            ctx.notify_clips_updated()

        ctx.set_progress(82, "rendered")

        # ---------------- STAGE 4: SEMI-AUTO REVIEW OR AUTOPILOT UPLOAD ----------------
        if cfg.mode == "semi_auto":
            ctx.log(
                "review",
                f"All {len(rendered_clips)} clip(s) rendered and ready for review & approval.",
            )
            return "waiting_review"

        # Autopilot mode: upload immediately
        uploader = self._uploader or YouTubeUploader(ctx.db.env)
        upload_opts = UploadOptions(
            privacy_status=cfg.privacy_status,
            dry_run=cfg.dry_run,
            add_shorts_hashtag=cfg.add_shorts_hashtag,
        )
        uploaded_ok = 0
        for idx, clip in enumerate(rendered_clips, start=1):
            ctx.check_cancelled()
            pct = 84 + int(((idx - 1) / max(1, total)) * 15)
            ctx.set_progress(pct, "uploading")
            ctx.log(
                "uploading",
                f"Uploading clip {idx}/{total} to YouTube Shorts "
                f"(privacy={upload_opts.privacy_status}, dry_run={upload_opts.dry_run})...",
            )
            try:
                updated_clip, res = await upload_single_clip(
                    ctx.db,
                    clip.id,
                    options=upload_opts,
                    uploader=uploader,
                    log_fn=lambda msg: ctx.log("uploading", msg),
                )
                uploaded_ok += 1
                ctx.log("uploading", f"Uploaded clip #{clip.clip_index}: {res.url}")
                ctx.notify_clips_updated()
            except Exception as exc:
                ctx.log("uploading", f"Failed to upload clip #{clip.clip_index}: {exc}", level="error")
                ctx.notify_clips_updated()

        if uploaded_ok == 0:
            raise RuntimeError("Autopilot failed: none of the clips could be uploaded.")

        ctx.log("uploading", f"Autopilot completed: {uploaded_ok}/{total} clip(s) uploaded.")
        return "completed"
