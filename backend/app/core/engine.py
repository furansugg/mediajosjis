from __future__ import annotations

import asyncio
import traceback
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from app.automations.base import BaseAutomation
from app.database import Database
from app.models import AppSettingsDTO


class JobCancelledError(RuntimeError):
    """Raised when a running job is cancelled by the user."""


class EventBus:
    """In-memory pub/sub for live SSE streaming and CLI callbacks."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def publish(self, job_id: str, event: dict[str, Any]) -> None:
        queues = list(self._subscribers.get(job_id, ()))
        for q in queues:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    async def subscribe(self, job_id: str) -> AsyncIterator[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._subscribers[job_id].add(q)
        try:
            while True:
                event = await q.get()
                yield event
        finally:
            self._subscribers[job_id].discard(q)
            if not self._subscribers[job_id]:
                self._subscribers.pop(job_id, None)


@dataclass
class JobContext:
    job_id: str
    config: dict[str, Any]
    db: Database
    settings: AppSettingsDTO
    work_dir: Path
    event_bus: EventBus
    cancel_event: asyncio.Event
    on_event: Callable[[dict[str, Any]], None] | None = None
    _progress: int = field(default=0, init=False)

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise JobCancelledError("Job cancelled by user")

    def log(self, stage: str, message: str, level: str = "info") -> None:
        log_dto = self.db.add_log(self.job_id, stage, message, level=level)
        evt = {"type": "log", "log": log_dto.model_dump()}
        self.event_bus.publish(self.job_id, evt)
        if self.on_event:
            self.on_event(evt)

    def set_progress(self, progress: int, stage: str, status: str | None = None) -> None:
        self._progress = max(0, min(100, int(progress)))
        self.db.update_job(
            self.job_id,
            progress=self._progress,
            current_stage=stage,
            status=status,
        )
        evt = {
            "type": "progress",
            "job_id": self.job_id,
            "progress": self._progress,
            "stage": stage,
            "status": status or "running",
        }
        self.event_bus.publish(self.job_id, evt)
        if self.on_event:
            self.on_event(evt)

    def notify_clips_updated(self) -> None:
        clips = [c.model_dump() for c in self.db.list_clips_for_job(self.job_id)]
        evt = {"type": "clips", "job_id": self.job_id, "clips": clips}
        self.event_bus.publish(self.job_id, evt)
        if self.on_event:
            self.on_event(evt)


class AutomationRegistry:
    """Extensible registry so new automation modules plug into MediaJosJis cleanly."""

    def __init__(self) -> None:
        self._modules: dict[str, BaseAutomation] = {}

    def register(self, module: BaseAutomation) -> None:
        self._modules[module.name] = module

    def get(self, name: str) -> BaseAutomation:
        if name not in self._modules:
            raise KeyError(f"Unknown automation module: {name}")
        return self._modules[name]

    def list_modules(self) -> list[dict[str, str]]:
        return [
            {"name": m.name, "title": m.title, "description": m.description}
            for m in self._modules.values()
        ]


class JobRunner:
    """Manages job execution for both FastAPI background tasks and Headless CLI runs."""

    def __init__(self, db: Database, registry: AutomationRegistry, event_bus: EventBus | None = None) -> None:
        self.db = db
        self.registry = registry
        self.event_bus = event_bus or EventBus()
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}

    def submit(
        self,
        automation_type: str,
        mode: str,
        config: dict[str, Any],
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> str:
        # Validate automation exists before inserting job
        self.registry.get(automation_type)
        job_id = self.db.create_job(automation_type, mode, config)
        cancel_event = asyncio.Event()
        self._cancel_events[job_id] = cancel_event
        task = asyncio.create_task(self.execute_job(job_id, cancel_event=cancel_event, on_event=on_event))
        self._tasks[job_id] = task
        task.add_done_callback(lambda _t: self._cleanup(job_id))
        return job_id

    async def execute_job(
        self,
        job_id: str,
        *,
        cancel_event: asyncio.Event | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        row = self.db.get_job_row(job_id)
        if not row:
            raise ValueError(f"Job not found: {job_id}")

        import json

        config = json.loads(row["config_json"])
        automation = self.registry.get(row["automation_type"])
        work_dir = self.db.env.media_dir / job_id
        work_dir.mkdir(parents=True, exist_ok=True)

        ctx = JobContext(
            job_id=job_id,
            config=config,
            db=self.db,
            settings=self.db.get_runtime_settings(),
            work_dir=work_dir,
            event_bus=self.event_bus,
            cancel_event=cancel_event or asyncio.Event(),
            on_event=on_event,
        )

        self.db.update_job(job_id, status="running", progress=1, current_stage="starting", clear_error=True)
        ctx.log("engine", f"Starting automation '{automation.name}' (mode={row['mode']})")

        try:
            final_status = await automation.run(ctx)
            final_stage = "waiting_review" if final_status == "waiting_review" else "completed"
            self.db.update_job(job_id, status=final_status, progress=100, current_stage=final_stage)
            evt = {
                "type": "status",
                "job_id": job_id,
                "status": final_status,
                "progress": 100,
                "stage": final_stage,
            }
            self.event_bus.publish(job_id, evt)
            if on_event:
                on_event(evt)
        except JobCancelledError:
            self.db.update_job(job_id, status="cancelled", current_stage="cancelled", error="Cancelled by user")
            ctx.log("engine", "Job cancelled by user", level="warning")
            evt = {"type": "status", "job_id": job_id, "status": "cancelled"}
            self.event_bus.publish(job_id, evt)
            if on_event:
                on_event(evt)
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            self.db.update_job(job_id, status="failed", current_stage="failed", error=err_msg)
            ctx.log("engine", f"Job failed: {err_msg}", level="error")
            ctx.log("engine", traceback.format_exc()[-1000:], level="debug")
            evt = {"type": "status", "job_id": job_id, "status": "failed", "error": err_msg}
            self.event_bus.publish(job_id, evt)
            if on_event:
                on_event(evt)

    def cancel(self, job_id: str) -> bool:
        ev = self._cancel_events.get(job_id)
        if ev:
            ev.set()
            return True
        return False

    def _cleanup(self, job_id: str) -> None:
        self._tasks.pop(job_id, None)
        self._cancel_events.pop(job_id, None)

    async def shutdown(self) -> None:
        for ev in self._cancel_events.values():
            ev.set()
        tasks = list(self._tasks.values())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
