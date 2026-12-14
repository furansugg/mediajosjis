from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.automations.youtube_clipper.pipeline import (
    rerender_single_clip,
    smart_snap_single_clip,
    upload_single_clip,
)
from app.models import ClipDTO, UpdateClipRequest, UploadClipRequest
from app.runtime import AppRuntime
from app.uploaders.base import UploadOptions


class SmartSnapRequest(BaseModel):
    start_sec: float | None = None
    end_sec: float | None = None

router = APIRouter(prefix="/api", tags=["clips"])


def _rt(request: Request) -> AppRuntime:
    return request.app.state.runtime


@router.get("/clips/{clip_id}", response_model=ClipDTO)
async def get_clip(clip_id: str, request: Request) -> ClipDTO:
    clip = _rt(request).db.get_clip(clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    return clip


@router.patch("/clips/{clip_id}", response_model=ClipDTO)
async def update_clip(clip_id: str, payload: UpdateClipRequest, request: Request) -> ClipDTO:
    rt = _rt(request)
    existing = rt.db.get_clip(clip_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Clip not found")

    updates = payload.model_dump(exclude_none=True)
    new_start = updates.get("start_sec", existing.start_sec)
    new_end = updates.get("end_sec", existing.end_sec)
    if new_end <= new_start + 1.0:
        raise HTTPException(status_code=400, detail="end_sec must be at least 1 second after start_sec")

    updated = rt.db.update_clip(clip_id, **updates)
    assert updated is not None
    return updated


@router.post("/clips/{clip_id}/rerender", response_model=ClipDTO)
async def rerender_clip(clip_id: str, request: Request) -> ClipDTO:
    rt = _rt(request)
    try:
        return await rerender_single_clip(rt.db, clip_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Re-render failed: {exc}") from exc


@router.post("/clips/{clip_id}/smart-snap")
async def smart_snap_clip(
    clip_id: str,
    request: Request,
    payload: SmartSnapRequest | None = None,
) -> dict[str, Any]:
    rt = _rt(request)
    try:
        updated, res = await smart_snap_single_clip(
            rt.db,
            clip_id,
            start_sec=payload.start_sec if payload else None,
            end_sec=payload.end_sec if payload else None,
        )
        return {
            "clip": updated.model_dump(),
            "start_sec": res.start_sec,
            "end_sec": res.end_sec,
            "original_start": res.original_start,
            "original_end": res.original_end,
            "methods": res.methods,
        }
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Smart snap failed: {exc}") from exc


@router.post("/clips/{clip_id}/upload")
async def upload_clip(clip_id: str, payload: UploadClipRequest, request: Request) -> dict[str, Any]:
    rt = _rt(request)
    clip = rt.db.get_clip(clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")

    settings = rt.db.get_runtime_settings()
    opts = UploadOptions(
        privacy_status=payload.privacy_status or clip.upload_privacy,
        publish_at=payload.publish_at,
        dry_run=payload.dry_run,
        add_shorts_hashtag=settings.default_add_shorts_hashtag,
    )
    try:
        updated_clip, res = await upload_single_clip(
            rt.db,
            clip_id,
            options=opts,
            uploader=rt.uploader,
        )
        # If all non-discarded clips in job are now uploaded, mark job completed
        siblings = rt.db.list_clips_for_job(clip.job_id)
        active = [c for c in siblings if c.status != "discarded"]
        if active and all(c.status == "uploaded" for c in active):
            rt.db.update_job(clip.job_id, status="completed", progress=100, current_stage="completed")
        return {
            "clip": updated_clip.model_dump(),
            "upload": {
                "platform": res.platform,
                "video_id": res.video_id,
                "url": res.url,
                "privacy_status": res.privacy_status,
                "dry_run": res.dry_run,
            },
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Upload failed: {exc}") from exc


@router.post("/jobs/{job_id}/upload-all")
async def upload_all_clips(job_id: str, payload: UploadClipRequest, request: Request) -> dict[str, Any]:
    rt = _rt(request)
    if not rt.db.get_job_row(job_id):
        raise HTTPException(status_code=404, detail="Job not found")

    clips = [c for c in rt.db.list_clips_for_job(job_id) if c.status == "ready"]
    if not clips:
        raise HTTPException(status_code=400, detail="No clips in 'ready' state to upload")

    settings = rt.db.get_runtime_settings()
    uploaded: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for clip in clips:
        opts = UploadOptions(
            privacy_status=payload.privacy_status or clip.upload_privacy,
            publish_at=payload.publish_at,
            dry_run=payload.dry_run,
            add_shorts_hashtag=settings.default_add_shorts_hashtag,
        )
        try:
            updated_clip, res = await upload_single_clip(
                rt.db,
                clip.id,
                options=opts,
                uploader=rt.uploader,
            )
            uploaded.append({"clip_id": updated_clip.id, "url": res.url, "dry_run": res.dry_run})
        except Exception as exc:
            errors.append({"clip_id": clip.id, "error": str(exc)})

    if uploaded and not errors:
        rt.db.update_job(job_id, status="completed", progress=100, current_stage="completed")

    return {"uploaded": uploaded, "errors": errors}


@router.delete("/clips/{clip_id}")
async def discard_clip(clip_id: str, request: Request) -> dict[str, Any]:
    rt = _rt(request)
    clip = rt.db.get_clip(clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")

    for p_str in (clip.output_path, clip.subtitle_path):
        if p_str:
            p = Path(p_str)
            if p.is_file():
                try:
                    p.unlink()
                except OSError:
                    pass

    updated = rt.db.update_clip(clip_id, status="discarded", output_path=None, subtitle_path=None)
    return {"discarded": True, "clip": updated.model_dump() if updated else None}
