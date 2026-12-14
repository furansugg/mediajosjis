from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Optional

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from app.automations.youtube_clipper.pipeline import upload_single_clip
from app.core.health import run_health_check
from app.core.llm import NineRouterClient, NineRouterError
from app.models import (
    BgAnimation,
    ClipJobConfig,
    CropMode,
    PrivacyStatus,
    SourceCreditConfig,
    SourceCreditPosition,
    WatermarkConfig,
    WatermarkPosition,
)
from app.runtime import build_runtime
from app.uploaders.base import UploadOptions

app = typer.Typer(
    name="mediajosjis",
    help="MediaJosJis — Modular Automation Platform (Headless CLI & Server)",
    no_args_is_help=True,
)
auth_app = typer.Typer(help="Manage external platform OAuth connections")
app.add_typer(auth_app, name="auth")

console = Console()


def _resolve_watermark(
    *,
    watermark_text: str | None,
    watermark_image: str | None,
    watermark_pos: WatermarkPosition,
    watermark_opacity: float,
    watermark_scale: int,
    watermark_font_size: int,
    no_watermark: bool,
    default_wm: WatermarkConfig,
) -> WatermarkConfig:
    if no_watermark:
        return WatermarkConfig(enabled=False, type="none")
    if watermark_image:
        return WatermarkConfig(
            enabled=True,
            type="image",
            image_path=str(Path(watermark_image).resolve()),
            position=watermark_pos,
            opacity=watermark_opacity,
            scale_pct=watermark_scale,
        )
    if watermark_text:
        return WatermarkConfig(
            enabled=True,
            type="text",
            text=watermark_text,
            position=watermark_pos,
            opacity=watermark_opacity,
            font_size=watermark_font_size,
        )
    return default_wm


@app.command()
def doctor(
    json_out: bool = typer.Option(False, "--json", help="Print machine-readable JSON output"),
) -> None:
    """Check FFmpeg, libass, yt-dlp, 9router proxy, and YouTube OAuth readiness."""
    rt = build_runtime()
    report = asyncio.run(run_health_check(rt.db))
    if json_out:
        typer.echo(report.model_dump_json(indent=2))
        raise typer.Exit(code=0 if report.status == "ok" else 1)

    table = Table(title=f"MediaJosJis Doctor — {report.platform}")
    table.add_column("Component", style="bold")
    table.add_column("Status")
    table.add_column("Details")

    for name, chk in [
        ("FFmpeg", report.ffmpeg),
        ("FFprobe", report.ffprobe),
        ("libass (Subtitles)", report.libass),
        ("yt-dlp", report.yt_dlp),
        ("9Router Proxy", report.nine_router),
        ("YouTube OAuth", report.youtube_oauth),
    ]:
        badge = "[green]OK[/green]" if chk.ok else "[yellow]WARN[/yellow]"
        info = chk.detail
        if chk.path:
            info += f" ({chk.path})"
        table.add_row(name, badge, info)

    console.print(table)
    if report.available_models:
        console.print(
            f"[cyan]9Router models ({len(report.available_models)}):[/cyan] "
            + ", ".join(m.id for m in report.available_models[:12])
        )
    raise typer.Exit(code=0 if report.status == "ok" else 1)


@app.command()
def models(
    base_url: Optional[str] = typer.Option(None, "--base-url", help="Override 9router base URL"),
    json_out: bool = typer.Option(False, "--json", help="Output JSON"),
) -> None:
    """List models & combos exposed by your local 9router proxy."""
    rt = build_runtime()
    settings = rt.db.get_runtime_settings()
    client = NineRouterClient(
        base_url=base_url or settings.llm_base_url,
        api_key=settings.llm_api_key,
    )
    try:
        items = asyncio.run(client.list_models(timeout=5.0))
    except NineRouterError as exc:
        if json_out:
            typer.echo(json.dumps({"error": str(exc)}))
        else:
            console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1)

    if json_out:
        typer.echo(json.dumps([m.model_dump() for m in items], indent=2))
        return

    table = Table(title=f"9Router Models ({client.base_url})")
    table.add_column("Model ID", style="cyan")
    table.add_column("Owner / Provider")
    for m in items:
        table.add_row(m.id, m.owned_by)
    console.print(table)


@auth_app.command("youtube")
def auth_youtube(
    secrets_file: Optional[Path] = typer.Option(
        None, "--secrets", help="Optional path to Google OAuth client_secrets.json to copy"
    ),
    no_browser: bool = typer.Option(
        False,
        "--no-browser",
        help="Headless Linux VPS mode: print OAuth URL and paste redirect URL/code in terminal",
    ),
    port: int = typer.Option(0, "--port", help="Local callback port (0 = random)"),
) -> None:
    """Authenticate YouTube Data API v3 once for headless or web uploads."""
    rt = build_runtime()
    if secrets_file:
        rt.uploader.save_client_secrets(secrets_file.read_bytes())
        console.print(f"[green]Saved client_secrets.json to {rt.uploader.client_secrets_path}[/green]")

    if not rt.uploader.has_client_secrets():
        console.print(
            f"[red]client_secrets.json not found at {rt.uploader.client_secrets_path}[/red]\n"
            "Pass --secrets path/to/client_secrets.json or upload it via Web Settings."
        )
        raise typer.Exit(code=1)

    if no_browser:
        flow, auth_url = rt.uploader.start_console_auth()
        console.print("\n[bold cyan]Headless VPS YouTube OAuth[/bold cyan]")
        console.print("1. Open this URL in any browser (e.g. on your laptop/phone):\n")
        console.print(auth_url)
        console.print(
            "\n2. Approve access, then copy the FULL redirect URL (or just the `code=...` value) and paste below."
        )
        pasted = typer.prompt("Paste redirect URL or authorization code")
        rt.uploader.finish_console_auth(flow, pasted)
    else:
        console.print("Opening browser for Google OAuth consent...")
        rt.uploader.authorize_local_server(port=port)

    st = rt.uploader.get_status()
    console.print(
        f"[green]Connected![/green] Channel: [bold]{st.channel_title or 'Unknown'}[/bold] "
        f"(token saved at {rt.uploader.token_path})"
    )


@app.command()
def clip(
    url: str = typer.Argument(..., help="YouTube video URL"),
    clips: int = typer.Option(3, "--clips", "-n", min=1, max=15, help="Number of clips to generate"),
    min_sec: int = typer.Option(25, "--min-sec", min=5, max=175, help="Minimum clip duration (sec)"),
    max_sec: int = typer.Option(58, "--max-sec", min=10, max=180, help="Maximum clip duration (sec)"),
    crop: CropMode = typer.Option("center_crop", "--crop", help="Framing mode: center_crop or blur_bg"),
    bg_anim: BgAnimation = typer.Option("retro_grid", "--bg-anim", help="Blur BG animation: retro_grid or none"),
    no_subs: bool = typer.Option(False, "--no-subs", help="Disable burned-in subtitles"),
    watermark_text: Optional[str] = typer.Option(None, "--watermark-text", help="Burned-in text watermark (e.g. @channel)"),
    watermark_image: Optional[str] = typer.Option(None, "--watermark-image", help="Path to transparent PNG logo watermark"),
    watermark_pos: WatermarkPosition = typer.Option("top_right", "--watermark-pos", help="Watermark position"),
    watermark_opacity: float = typer.Option(0.75, "--watermark-opacity", min=0.1, max=1.0, help="Watermark opacity"),
    watermark_scale: int = typer.Option(18, "--watermark-scale", min=5, max=45, help="PNG watermark width % of 1080px"),
    watermark_font_size: int = typer.Option(36, "--watermark-font-size", min=16, max=96, help="Text watermark font size"),
    no_watermark: bool = typer.Option(False, "--no-watermark", help="Force disable watermark even if enabled in defaults"),
    no_source_credit: bool = typer.Option(False, "--no-source-credit", help="Disable burned-in source channel credit"),
    source_prefix: str = typer.Option("Source:", "--source-prefix", help="Prefix before source channel name (e.g. Source:, SC:, Credit:)"),
    source_text: str = typer.Option("", "--source-text", help="Override source channel text (blank = auto YouTube channel name)"),
    source_pos: SourceCreditPosition = typer.Option("below_video", "--source-pos", help="Source credit position: below_video|top_left|top_right|bottom_left"),
    model: str = typer.Option("", "--model", "-m", help="9router model/combo ID (blank = default/auto)"),
    no_ai: bool = typer.Option(False, "--no-ai", help="Skip 9router AI and use Heatmap/rule-based fallback"),
    no_smart_snap: bool = typer.Option(False, "--no-smart-snap", help="Disable sentence/pause & audio silence start/end snapping"),
    autopilot: bool = typer.Option(False, "--autopilot", help="Automatically upload clips to YouTube Shorts"),
    privacy: PrivacyStatus = typer.Option("private", "--privacy", help="YouTube upload privacy: private|unlisted|public"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Simulate YouTube upload without using API quota"),
    json_out: bool = typer.Option(False, "--json", help="Print JSON summary to stdout"),
) -> None:
    """Run YouTube Auto-Clip (and optional Autopilot Upload) headlessly from CLI."""
    rt = build_runtime()
    defaults = rt.db.get_runtime_settings()
    wm = _resolve_watermark(
        watermark_text=watermark_text,
        watermark_image=watermark_image,
        watermark_pos=watermark_pos,
        watermark_opacity=watermark_opacity,
        watermark_scale=watermark_scale,
        watermark_font_size=watermark_font_size,
        no_watermark=no_watermark,
        default_wm=defaults.default_watermark,
    )

    cfg = ClipJobConfig(
        url=url,
        clip_count=clips,
        min_duration=min_sec,
        max_duration=max_sec,
        crop_mode=crop,
        bg_animation=bg_anim,
        subtitle_enabled=not no_subs,
        watermark=wm,
        source_credit=SourceCreditConfig(
            enabled=not no_source_credit,
            prefix=source_prefix,
            text=source_text,
            position=source_pos,
        ),
        model=model,
        use_ai=not no_ai,
        smart_boundary_snap=not no_smart_snap,
        mode="autopilot" if autopilot else "semi_auto",
        privacy_status=privacy,
        dry_run=dry_run,
    )

    job_id = rt.db.create_job("youtube_clipper", cfg.mode, cfg.model_dump())

    def _on_event(evt: dict) -> None:
        if json_out:
            return
        if evt.get("type") == "log":
            lg = evt["log"]
            lvl = lg.get("level", "info")
            color = {"error": "red", "warning": "yellow", "debug": "dim"}.get(lvl, "white")
            console.print(f"[dim][{lg.get('stage')}][/dim] [{color}]{lg.get('message')}[/{color}]")

    asyncio.run(rt.runner.execute_job(job_id, on_event=_on_event))
    detail = rt.db.get_job_detail(job_id)
    assert detail is not None

    if json_out:
        typer.echo(detail.model_dump_json(indent=2))
        raise typer.Exit(code=0 if detail.status in ("completed", "waiting_review") else 1)

    table = Table(title=f"Job {detail.id} — Status: {detail.status.upper()}")
    table.add_column("Clip ID", style="cyan")
    table.add_column("#")
    table.add_column("Range")
    table.add_column("Score")
    table.add_column("Status")
    table.add_column("Title / Output")
    for c in detail.clips:
        extra = c.youtube_url or c.output_path or ""
        table.add_row(
            c.id,
            str(c.clip_index),
            f"{c.start_sec:.1f}s-{c.end_sec:.1f}s",
            str(c.viral_score),
            c.status,
            f"{c.title}\n[dim]{extra}[/dim]",
        )
    console.print(table)
    if detail.status == "failed":
        console.print(f"[red]Error:[/red] {detail.error}")
        raise typer.Exit(code=1)


@app.command()
def reanalyze(
    job_id: str = typer.Argument(..., help="Existing job ID whose cached video & transcript will be reused"),
    clips: Optional[int] = typer.Option(None, "--clips", "-n", min=1, max=15),
    crop: Optional[CropMode] = typer.Option(None, "--crop"),
    bg_anim: Optional[BgAnimation] = typer.Option(None, "--bg-anim", help="Blur BG animation: retro_grid or none"),
    no_source_credit: bool = typer.Option(False, "--no-source-credit", help="Disable source channel credit"),
    source_prefix: Optional[str] = typer.Option(None, "--source-prefix"),
    source_pos: Optional[SourceCreditPosition] = typer.Option(None, "--source-pos"),
    model: Optional[str] = typer.Option(None, "--model", "-m"),
    no_ai: bool = typer.Option(False, "--no-ai"),
    no_smart_snap: bool = typer.Option(False, "--no-smart-snap"),
    autopilot: bool = typer.Option(False, "--autopilot"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Re-analyze & re-render clips from an existing job without re-downloading from YouTube."""
    rt = build_runtime()
    orig = rt.db.get_job_detail(job_id)
    if not orig:
        console.print(f"[red]Job not found: {job_id}[/red]")
        raise typer.Exit(code=1)

    merged = dict(orig.config)
    if clips is not None:
        merged["clip_count"] = clips
    if crop is not None:
        merged["crop_mode"] = crop
    if bg_anim is not None:
        merged["bg_animation"] = bg_anim
    sc = SourceCreditConfig.model_validate(merged.get("source_credit") or {})
    if no_source_credit:
        sc.enabled = False
    if source_prefix is not None:
        sc.prefix = source_prefix
    if source_pos is not None:
        sc.position = source_pos
    merged["source_credit"] = sc.model_dump()
    if model is not None:
        merged["model"] = model
    if no_ai:
        merged["use_ai"] = False
    merged["smart_boundary_snap"] = not no_smart_snap
    if autopilot:
        merged["mode"] = "autopilot"
    if dry_run:
        merged["dry_run"] = True
    merged["reuse_source_job_id"] = job_id

    cfg = ClipJobConfig.model_validate(merged)
    new_job_id = rt.db.create_job(orig.automation_type, cfg.mode, cfg.model_dump())

    def _on_event(evt: dict) -> None:
        if json_out:
            return
        if evt.get("type") == "log":
            lg = evt["log"]
            lvl = lg.get("level", "info")
            color = {"error": "red", "warning": "yellow", "debug": "dim"}.get(lvl, "white")
            console.print(f"[dim][{lg.get('stage')}][/dim] [{color}]{lg.get('message')}[/{color}]")

    asyncio.run(rt.runner.execute_job(new_job_id, on_event=_on_event))
    detail = rt.db.get_job_detail(new_job_id)
    assert detail is not None

    if json_out:
        typer.echo(detail.model_dump_json(indent=2))
        raise typer.Exit(code=0 if detail.status in ("completed", "waiting_review") else 1)

    table = Table(title=f"Re-analyzed Job {detail.id} (from {job_id}) — {detail.status.upper()}")
    table.add_column("Clip ID", style="cyan")
    table.add_column("#")
    table.add_column("Range")
    table.add_column("Dur")
    table.add_column("Score")
    table.add_column("Title")
    for c in detail.clips:
        table.add_row(
            c.id,
            str(c.clip_index),
            f"{c.start_sec:.2f}s-{c.end_sec:.2f}s",
            f"{c.duration_sec:.1f}s",
            str(c.viral_score),
            c.title,
        )
    console.print(table)


@app.command()
def batch(
    urls_file: Path = typer.Argument(..., exists=True, readable=True, help="Text file with 1 YouTube URL per line"),
    clips: int = typer.Option(3, "--clips", "-n", min=1, max=15),
    crop: CropMode = typer.Option("center_crop", "--crop"),
    no_subs: bool = typer.Option(False, "--no-subs"),
    watermark_text: Optional[str] = typer.Option(None, "--watermark-text"),
    watermark_image: Optional[str] = typer.Option(None, "--watermark-image"),
    watermark_pos: WatermarkPosition = typer.Option("top_right", "--watermark-pos"),
    watermark_opacity: float = typer.Option(0.75, "--watermark-opacity"),
    watermark_scale: int = typer.Option(18, "--watermark-scale"),
    no_watermark: bool = typer.Option(False, "--no-watermark"),
    model: str = typer.Option("", "--model", "-m"),
    no_ai: bool = typer.Option(False, "--no-ai"),
    autopilot: bool = typer.Option(False, "--autopilot"),
    privacy: PrivacyStatus = typer.Option("private", "--privacy"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Headless batch processor for a text file of YouTube URLs (great for cron/Task Scheduler)."""
    urls = [
        line.strip()
        for line in urls_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not urls:
        console.print("[yellow]No URLs found in file.[/yellow]")
        raise typer.Exit(code=1)

    rt = build_runtime()
    defaults = rt.db.get_runtime_settings()
    wm = _resolve_watermark(
        watermark_text=watermark_text,
        watermark_image=watermark_image,
        watermark_pos=watermark_pos,
        watermark_opacity=watermark_opacity,
        watermark_scale=watermark_scale,
        watermark_font_size=defaults.default_watermark.font_size,
        no_watermark=no_watermark,
        default_wm=defaults.default_watermark,
    )

    results = []
    for idx, url in enumerate(urls, start=1):
        if not json_out:
            console.rule(f"[{idx}/{len(urls)}] {url}")
        cfg = ClipJobConfig(
            url=url,
            clip_count=clips,
            crop_mode=crop,
            subtitle_enabled=not no_subs,
            watermark=wm,
            model=model,
            use_ai=not no_ai,
            mode="autopilot" if autopilot else "semi_auto",
            privacy_status=privacy,
            dry_run=dry_run,
        )
        job_id = rt.db.create_job("youtube_clipper", cfg.mode, cfg.model_dump())
        asyncio.run(rt.runner.execute_job(job_id))
        detail = rt.db.get_job_detail(job_id)
        if detail:
            results.append(detail.model_dump())
            if not json_out:
                console.print(f"Job [cyan]{detail.id}[/cyan] -> [bold]{detail.status}[/bold] ({len(detail.clips)} clips)")

    if json_out:
        typer.echo(json.dumps(results, indent=2))


@app.command()
def upload(
    clip_id: str = typer.Argument(..., help="Clip ID to upload"),
    privacy: PrivacyStatus = typer.Option("private", "--privacy"),
    publish_at: Optional[str] = typer.Option(None, "--publish-at", help="Optional RFC3339 schedule timestamp"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Upload a previously rendered clip to YouTube Shorts."""
    rt = build_runtime()
    settings = rt.db.get_runtime_settings()
    opts = UploadOptions(
        privacy_status=privacy,
        publish_at=publish_at,
        dry_run=dry_run,
        add_shorts_hashtag=settings.default_add_shorts_hashtag,
    )
    updated_clip, res = asyncio.run(
        upload_single_clip(rt.db, clip_id, options=opts, uploader=rt.uploader)
    )
    if json_out:
        typer.echo(json.dumps({"clip": updated_clip.model_dump(), "url": res.url, "dry_run": res.dry_run}, indent=2))
    else:
        console.print(f"[green]Uploaded![/green] {res.url} (privacy={res.privacy_status}, dry_run={res.dry_run})")


@app.command()
def status(
    job_id: Optional[str] = typer.Argument(None, help="Optional Job ID for detailed view"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Inspect recent jobs or a specific job's clips."""
    rt = build_runtime()
    if job_id:
        detail = rt.db.get_job_detail(job_id)
        if not detail:
            console.print(f"[red]Job not found: {job_id}[/red]")
            raise typer.Exit(code=1)
        if json_out:
            typer.echo(detail.model_dump_json(indent=2))
            return
        console.print(f"[bold]{detail.id}[/bold] | {detail.status} ({detail.progress}%) | {detail.source_title or ''}")
        for c in detail.clips:
            console.print(f"  - [{c.id}] #{c.clip_index} {c.status} | {c.title} | {c.youtube_url or c.output_path}")
        return

    jobs = rt.db.list_jobs(limit=20)
    if json_out:
        typer.echo(json.dumps([j.model_dump() for j in jobs], indent=2))
        return
    table = Table(title="Recent Automation Jobs")
    table.add_column("Job ID", style="cyan")
    table.add_column("Status")
    table.add_column("Mode")
    table.add_column("Clips")
    table.add_column("Source Title")
    for j in jobs:
        table.add_row(j.id, j.status, j.mode, f"{j.uploaded_count}/{j.clip_count}", j.source_title or j.config.get("url", ""))
    console.print(table)


@app.command()
def server(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host (use 0.0.0.0 on Linux VPS)"),
    port: int = typer.Option(8000, "--port", help="Bind port"),
    headless: bool = typer.Option(False, "--headless", help="Run API + worker only without serving web UI"),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload on code changes (dev only)"),
) -> None:
    """Start MediaJosJis API server (and static Web UI unless --headless is set)."""
    if reload:
        uvicorn.run("app.main:app", host=host, port=port, reload=True)
    else:
        from app.main import create_app

        application = create_app(headless=headless)
        uvicorn.run(application, host=host, port=port)


if __name__ == "__main__":
    app()
