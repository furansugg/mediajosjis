from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.core.engine import JobContext


class BaseAutomation(ABC):
    name: str
    title: str
    description: str

    @abstractmethod
    async def run(self, ctx: JobContext) -> str:
        """Execute automation workflow and return final job status ('completed' or 'waiting_review')."""
