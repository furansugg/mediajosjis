from __future__ import annotations

import platform
import subprocess
from typing import TYPE_CHECKING

import yt_dlp

from app.config import resolve_binary
from app.core.llm import NineRouterClient, NineRouterError
from app.models import ComponentCheck, HealthReport, ModelInfo

if TYPE_CHECKING:
    from app.database import Database


def _run_cmd(args: list[str], timeout: float = 8.0) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        return proc.returncode == 0, out.strip()
    except FileNotFoundError:
        return False, "Executable not found"
    except Exception as exc:
        return False, str(exc)


def check_ffmpeg(configured_ffmpeg: str, configured_ffprobe: str) -> tuple[ComponentCheck, ComponentCheck, ComponentCheck]:
    ffmpeg_bin = resolve_binary(configured_ffmpeg, "ffmpeg")
    ffprobe_bin = resolve_binary(configured_ffprobe, "ffprobe")

    ok_ff, out_ff = _run_cmd([ffmpeg_bin, "-version"])
    ff_version = out_ff.splitlines()[0] if ok_ff and out_ff else None
    ffmpeg_check = ComponentCheck(
        ok=ok_ff,
        detail="FFmpeg ready" if ok_ff else f"FFmpeg not accessible ({out_ff[:120]})",
        path=ffmpeg_bin if ok_ff else None,
        version=ff_version,
    )

    ok_fp, out_fp = _run_cmd([ffprobe_bin, "-version"])
    fp_version = out_fp.splitlines()[0] if ok_fp and out_fp else None
    ffprobe_check = ComponentCheck(
        ok=ok_fp,
        detail="FFprobe ready" if ok_fp else f"FFprobe not accessible ({out_fp[:120]})",
        path=ffprobe_bin if ok_fp else None,
        version=fp_version,
    )

    if ok_ff:
        ok_flt, out_flt = _run_cmd([ffmpeg_bin, "-hide_banner", "-filters"])
        has_ass = ok_flt and (" ass " in out_flt or " subtitles " in out_flt)
        libass_check = ComponentCheck(
            ok=has_ass,
            detail="libass (ass/subtitles filter) available"
            if has_ass
            else "FFmpeg build lacks libass/ass filter for burned-in subtitles",
        )
    else:
        libass_check = ComponentCheck(ok=False, detail="FFmpeg unavailable")

    return ffmpeg_check, ffprobe_check, libass_check


async def run_health_check(db: Database) -> HealthReport:
    rt = db.get_runtime_settings()
    ffmpeg_check, ffprobe_check, libass_check = check_ffmpeg(rt.ffmpeg_path, rt.ffprobe_path)

    yt_dlp_ver = getattr(yt_dlp.version, "__version__", "unknown")
    yt_dlp_check = ComponentCheck(ok=True, detail="yt-dlp ready", version=str(yt_dlp_ver))

    models: list[ModelInfo] = []
    client = NineRouterClient(base_url=rt.llm_base_url, api_key=rt.llm_api_key)
    try:
        models = await client.list_models(timeout=3.5)
        nine_router_check = ComponentCheck(
            ok=True,
            detail=f"Connected to 9router ({len(models)} model(s) available)",
            path=rt.llm_base_url,
        )
    except NineRouterError as exc:
        nine_router_check = ComponentCheck(
            ok=False,
            detail=f"Offline or unreachable ({exc})",
            path=rt.llm_base_url,
        )

    has_secrets = db.env.client_secrets_path.is_file()
    has_token = db.env.token_path.is_file()
    if has_secrets and has_token:
        yt_oauth_check = ComponentCheck(ok=True, detail="YouTube OAuth configured & token saved")
    elif has_secrets:
        yt_oauth_check = ComponentCheck(
            ok=False, detail="client_secrets.json found; sign in via Settings or `mediajosjis auth youtube`"
        )
    else:
        yt_oauth_check = ComponentCheck(
            ok=False,
            detail="Not configured (optional for dry-run; upload client_secrets.json in Settings for real upload)",
        )

    core_ok = ffmpeg_check.ok and ffprobe_check.ok and libass_check.ok and yt_dlp_check.ok
    return HealthReport(
        status="ok" if core_ok else "degraded",
        platform=f"{platform.system()} {platform.release()} ({platform.machine()})",
        ffmpeg=ffmpeg_check,
        ffprobe=ffprobe_check,
        libass=libass_check,
        yt_dlp=yt_dlp_check,
        nine_router=nine_router_check,
        youtube_oauth=yt_oauth_check,
        available_models=models,
    )
