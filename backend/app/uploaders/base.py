from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable

from app.models import ClipDTO, PrivacyStatus


@dataclass
class UploadOptions:
    privacy_status: PrivacyStatus = "private"
    publish_at: str | None = None
    dry_run: bool = False
    add_shorts_hashtag: bool = True


@dataclass
class UploadResult:
    platform: str
    video_id: str
    url: str
    privacy_status: str
    dry_run: bool = False


class BaseUploader(ABC):
    platform_name: str

    @abstractmethod
    def is_authenticated(self) -> bool:
        ...

    @abstractmethod
    def upload(
        self,
        clip: ClipDTO,
        options: UploadOptions,
        on_progress: Callable[[int], None] | None = None,
    ) -> UploadResult:
        ...
