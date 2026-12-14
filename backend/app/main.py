from __future__ import annotations

import base64
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import routes_auth, routes_clips, routes_jobs, routes_media, routes_settings
from app.runtime import AppRuntime, build_runtime


def create_app(runtime: AppRuntime | None = None, *, headless: bool = False) -> FastAPI:
    rt = runtime or build_runtime()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await rt.runner.shutdown()

    app = FastAPI(
        title="MediaJosJis Automation API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.runtime = rt

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Optional HTTP Basic Auth for public Linux VPS deployments (VPS_BASIC_AUTH=user:pass)
    vps_auth = (rt.db.env.vps_basic_auth or "").strip()
    if ":" in vps_auth:
        expected_user, expected_pass = vps_auth.split(":", 1)

        @app.middleware("http")
        async def basic_auth_guard(request: Request, call_next):
            if request.url.path == "/api/health/ping":
                return await call_next(request)
            auth_header = request.headers.get("Authorization", "")
            ok = False
            if auth_header.startswith("Basic "):
                try:
                    decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
                    if ":" in decoded:
                        u, p = decoded.split(":", 1)
                        ok = secrets.compare_digest(u, expected_user) and secrets.compare_digest(
                            p, expected_pass
                        )
                except Exception:
                    ok = False
            if not ok:
                return Response(
                    content="Authentication required",
                    status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="MediaJosJis"'},
                )
            return await call_next(request)

    app.include_router(routes_jobs.router)
    app.include_router(routes_clips.router)
    app.include_router(routes_settings.router)
    app.include_router(routes_auth.router)
    app.include_router(routes_media.router)

    # Serve built frontend SPA automatically when present (single-process mode for Linux VPS / prod)
    dist_dir = rt.db.env.frontend_dist_dir
    if not headless and dist_dir.is_dir() and (dist_dir / "index.html").is_file():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            candidate = Path(dist_dir) / full_path
            if full_path and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
