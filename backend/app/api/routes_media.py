from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from app.runtime import AppRuntime

router = APIRouter(prefix="/api/media", tags=["media"])


def _rt(request: Request) -> AppRuntime:
    return request.app.state.runtime


def _safe_filename(name: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._ -]", "", name).strip().replace(" ", "_")
    return (cleaned[:70] or fallback) + ".mp4"


@router.get("/clips/{clip_id}/video")
async def stream_clip_video(clip_id: str, request: Request) -> FileResponse:
    clip = _rt(request).db.get_clip(clip_id)
    if not clip or not clip.output_path or not Path(clip.output_path).is_file():
        raise HTTPException(status_code=404, detail="Rendered clip video not found")
    return FileResponse(path=clip.output_path, media_type="video/mp4")


@router.get("/clips/{clip_id}/download")
async def download_clip_video(clip_id: str, request: Request) -> FileResponse:
    clip = _rt(request).db.get_clip(clip_id)
    if not clip or not clip.output_path or not Path(clip.output_path).is_file():
        raise HTTPException(status_code=404, detail="Rendered clip video not found")
    filename = _safe_filename(clip.title, f"clip_{clip.clip_index}")
    return FileResponse(path=clip.output_path, media_type="video/mp4", filename=filename)


@router.get("/watermark")
async def get_watermark_image(request: Request) -> FileResponse:
    path = _rt(request).db.env.default_watermark_image_path
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No watermark image uploaded")
    return FileResponse(path=path, media_type="image/png")
