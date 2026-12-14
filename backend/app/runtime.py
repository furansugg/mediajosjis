from __future__ import annotations

from dataclasses import dataclass

from app.automations.youtube_clipper.pipeline import YouTubeClipperAutomation
from app.config import EnvSettings, env_settings
from app.core.engine import AutomationRegistry, EventBus, JobRunner
from app.database import Database
from app.uploaders.youtube import YouTubeUploader


@dataclass
class AppRuntime:
    db: Database
    registry: AutomationRegistry
    event_bus: EventBus
    runner: JobRunner
    uploader: YouTubeUploader


def build_runtime(cfg: EnvSettings | None = None) -> AppRuntime:
    env = cfg or env_settings
    db = Database(db_path=env.db_path, settings_cfg=env)
    uploader = YouTubeUploader(env)
    registry = AutomationRegistry()
    registry.register(YouTubeClipperAutomation(uploader=uploader))
    event_bus = EventBus()
    runner = JobRunner(db=db, registry=registry, event_bus=event_bus)
    return AppRuntime(
        db=db,
        registry=registry,
        event_bus=event_bus,
        runner=runner,
        uploader=uploader,
    )
