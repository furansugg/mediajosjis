from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.automations.youtube_clipper.downloader import probe_video
from app.models import (
    BgAnimation,
    ClipJobConfig,
    CreateJobRequest,
    CropMode,
    JobDetail,
    JobMode,
    JobSummary,
    ProbeVideoRequest,
    ProbeVideoResponse,
    SourceCreditConfig,
)
from app.runtime import AppRuntime


class ReanalyzeJobRequest(BaseModel):
    clip_count: int | None = None
    min_duration: int | None = None
    max_duration: int | None = None
    crop_mode: CropMode | None = None
    bg_animation: BgAnimation | None = None
    subtitle_enabled: bool | None = None
    source_credit: SourceCreditConfig | None = None
    model: str | None = None
    use_ai: bool | None = None
    smart_boundary_snap: bool | None = None
    mode: JobMode | None = None
    dry_run: bool | None = None

router = APIRouter(prefix="/api", tags=["jobs"])


def _rt(request: Request) -> AppRuntime:
    return request.app.state.runtime


@router.get("/automations")
async def list_automations(request: Request) -> list[dict[str, str]]:
    return _rt(request).registry.list_modules()


@router.post("/jobs/probe", response_model=ProbeVideoResponse)
async def probe_youtube_video(payload: ProbeVideoRequest, request: Request) -> ProbeVideoResponse:
    rt = _rt(request)
    settings = rt.db.get_runtime_settings()
    try:
        return await asyncio.to_thread(probe_video, payload.url, settings.ffmpeg_path)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to probe video: {exc}") from exc


@router.post("/jobs", response_model=JobDetail)
async def create_job(payload: CreateJobRequest, request: Request) -> JobDetail:
    rt = _rt(request)
    try:
        rt.registry.get(payload.automation_type)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    job_id = rt.runner.submit(
        automation_type=payload.automation_type,
        mode=payload.config.mode,
        config=payload.config.model_dump(),
    )
    detail = rt.db.get_job_detail(job_id)
    assert detail is not None
    return detail


@router.get("/jobs", response_model=list[JobSummary])
async def list_jobs(request: Request, limit: int = 50) -> list[JobSummary]:
    return _rt(request).db.list_jobs(limit=max(1, min(200, limit)))


@router.get("/jobs/{job_id}", response_model=JobDetail)
async def get_job(job_id: str, request: Request) -> JobDetail:
    detail = _rt(request).db.get_job_detail(job_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Job not found")
    return detail


@router.post("/jobs/{job_id}/reanalyze", response_model=JobDetail)
async def reanalyze_job(
    job_id: str,
    request: Request,
    payload: ReanalyzeJobRequest | None = None,
) -> JobDetail:
    """Create a new job that reuses the cached source video & transcript of an existing job."""
    rt = _rt(request)
    orig = rt.db.get_job_detail(job_id)
    if not orig:
        raise HTTPException(status_code=404, detail="Job not found")
    src = rt.db.get_source_video_full(job_id)
    if not src or not src.get("video_path") or not Path(src["video_path"]).is_file():
        raise HTTPException(status_code=400, detail="Cached source video file is missing for this job")

    merged = dict(orig.config)
    if merged.get("bg_animation") == "ambient_wave":
        merged["bg_animation"] = "retro_grid"
    if payload:
        merged.update(payload.model_dump(exclude_none=True))
    merged["reuse_source_job_id"] = job_id
    cfg = ClipJobConfig.model_validate(merged)

    new_job_id = rt.runner.submit(
        automation_type=orig.automation_type,
        mode=cfg.mode,
        config=cfg.model_dump(),
    )
    detail = rt.db.get_job_detail(new_job_id)
    assert detail is not None
    return detail


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(job_id: str, request: Request) -> dict[str, bool]:
    rt = _rt(request)
    row = rt.db.get_job_row(job_id)
    if not row:
        raise HTTPException(status_code=404, detail="Job not found")
    cancelled = rt.runner.cancel(job_id)
    if not cancelled and row["status"] in ("queued", "running"):
        rt.db.update_job(job_id, status="cancelled", current_stage="cancelled", error="Cancelled by user")
        cancelled = True
    return {"cancelled": cancelled}


@router.get("/jobs/{job_id}/events")
async def stream_job_events(job_id: str, request: Request) -> StreamingResponse:
    rt = _rt(request)
    detail = rt.db.get_job_detail(job_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Job not found")

    async def event_generator():
        # Emit initial snapshot immediately
        snapshot = {"type": "snapshot", "job": detail.model_dump()}
        yield f"data: {json.dumps(snapshot)}\n\n"
        if detail.status in ("completed", "failed", "cancelled", "waiting_review"):
            return

        gen = rt.event_bus.subscribe(job_id)
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(gen.__anext__(), timeout=15.0)
                    yield f"data: {json.dumps(evt)}\n\n"
                    if evt.get("type") == "status" and evt.get("status") in (
                        "completed",
                        "failed",
                        "cancelled",
                        "waiting_review",
                    ):
                        break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            await gen.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
