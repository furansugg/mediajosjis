from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse

from app.models import YouTubeAuthStatus
from app.runtime import AppRuntime

router = APIRouter(prefix="/api/auth/youtube", tags=["auth"])


def _rt(request: Request) -> AppRuntime:
    return request.app.state.runtime


@router.get("/status", response_model=YouTubeAuthStatus)
async def youtube_auth_status(request: Request) -> YouTubeAuthStatus:
    return await asyncio.to_thread(_rt(request).uploader.get_status)


@router.post("/credentials")
async def upload_client_secrets(
    request: Request,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    raw = await file.read()
    try:
        _rt(request).uploader.save_client_secrets(raw)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"saved": True}


@router.post("/token")
async def import_youtube_token(
    request: Request,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Import an existing youtube_token.json (ideal for headless Linux VPS)."""
    raw = await file.read()
    try:
        _rt(request).uploader.import_token_json(raw)
        status = await asyncio.to_thread(_rt(request).uploader.get_status)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"imported": True, "status": status.model_dump()}


@router.get("/login")
async def youtube_oauth_login(
    request: Request,
    redirect_uri: str | None = Query(default=None),
) -> dict[str, str]:
    try:
        auth_url, state = _rt(request).uploader.create_web_auth_url(redirect_uri=redirect_uri)
        return {"auth_url": auth_url, "state": state}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/callback", response_class=HTMLResponse)
async def youtube_oauth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str = Query(default=""),
    error: str | None = Query(default=None),
) -> HTMLResponse:
    if error:
        return HTMLResponse(
            content=f"<h2>YouTube OAuth cancelled/failed</h2><p>{error}</p><p>You can close this tab.</p>",
            status_code=400,
        )
    if not code:
        return HTMLResponse(
            content="<h2>Missing authorization code</h2>",
            status_code=400,
        )
    try:
        await asyncio.to_thread(_rt(request).uploader.exchange_web_code, state, code)
    except Exception as exc:
        return HTMLResponse(
            content=f"<h2>Failed to complete YouTube OAuth</h2><pre>{exc}</pre>",
            status_code=400,
        )

    return HTMLResponse(
        content="""<!doctype html>
<html>
<head><meta charset="utf-8"><title>YouTube Connected — MediaJosJis</title></head>
<body style="background:#09090b;color:#f4f4f5;font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
  <div style="text-align:center;max-width:420px;padding:32px;border:1px solid #27272a;border-radius:16px;background:#18181b;">
    <h2 style="color:#4ade80;margin-top:0;">YouTube Channel Connected!</h2>
    <p style="color:#a1a1aa;">Token berhasil disimpan secara lokal. Anda bisa menutup tab ini dan kembali ke MediaJosJis Dashboard.</p>
    <script>
      if (window.opener) {
        window.opener.postMessage({ type: 'youtube-oauth-done' }, '*');
        setTimeout(() => window.close(), 1200);
      }
    </script>
  </div>
</body>
</html>"""
    )


@router.post("/disconnect")
async def youtube_disconnect(request: Request) -> dict[str, bool]:
    _rt(request).uploader.disconnect()
    return {"disconnected": True}
