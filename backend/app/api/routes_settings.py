from __future__ import annotations

import io
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from PIL import Image

from app.core.health import run_health_check
from app.core.llm import NineRouterClient, NineRouterError
from app.models import AppSettingsDTO, HealthReport, ModelInfo, UpdateSettingsRequest
from app.runtime import AppRuntime

router = APIRouter(prefix="/api", tags=["settings"])


def _rt(request: Request) -> AppRuntime:
    return request.app.state.runtime


@router.get("/health/ping")
async def health_ping() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health", response_model=HealthReport)
async def health_report(request: Request) -> HealthReport:
    return await run_health_check(_rt(request).db)


@router.get("/settings", response_model=AppSettingsDTO)
async def get_settings(request: Request) -> AppSettingsDTO:
    return _rt(request).db.get_runtime_settings()


@router.put("/settings", response_model=AppSettingsDTO)
async def update_settings(payload: UpdateSettingsRequest, request: Request) -> AppSettingsDTO:
    return _rt(request).db.update_runtime_settings(payload)


@router.get("/models", response_model=list[ModelInfo])
async def list_9router_models(
    request: Request,
    base_url: str | None = Query(default=None),
    api_key: str | None = Query(default=None),
) -> list[ModelInfo]:
    rt_settings = _rt(request).db.get_runtime_settings()
    client = NineRouterClient(
        base_url=(base_url or rt_settings.llm_base_url).strip(),
        api_key=(api_key if api_key is not None else rt_settings.llm_api_key).strip(),
    )
    try:
        return await client.list_models(timeout=5.0)
    except NineRouterError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/settings/watermark-image")
async def upload_watermark_image(
    request: Request,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    rt = _rt(request)
    raw = await file.read()
    if not raw or len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Watermark image must be non-empty and <= 10MB")
    try:
        img = Image.open(io.BytesIO(raw)).convert("RGBA")
        # Cap excessive dimensions while preserving aspect ratio
        if img.width > 1200 or img.height > 1200:
            img.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
        target = rt.db.env.default_watermark_image_path
        target.parent.mkdir(parents=True, exist_ok=True)
        img.save(target, format="PNG")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image file: {exc}") from exc

    return {
        "saved": True,
        "url": "/api/media/watermark",
        "width": img.width,
        "height": img.height,
    }


@router.delete("/settings/watermark-image")
async def delete_watermark_image(request: Request) -> dict[str, bool]:
    target = _rt(request).db.env.default_watermark_image_path
    if target.is_file():
        target.unlink()
    return {"deleted": True}
