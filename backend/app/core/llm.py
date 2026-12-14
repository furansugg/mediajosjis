from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.models import ModelInfo


class NineRouterError(RuntimeError):
    """Raised when communication with the local 9router proxy fails."""


def extract_json_payload(text: str) -> Any:
    """Parse JSON from an LLM response even when wrapped in markdown fences or prose."""
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Empty response from LLM")

    # 1. Direct JSON parse
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # 2. Markdown ```json ... ``` or ``` ... ``` block
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        candidate = fence_match.group(1).strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    # 3. First outermost JSON object or array
    for open_ch, close_ch in [("{", "}"), ("[", "]")]:
        start = cleaned.find(open_ch)
        end = cleaned.rfind(close_ch)
        if start != -1 and end != -1 and end > start:
            candidate = cleaned[start : end + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                pass

    raise ValueError(f"Could not extract valid JSON from LLM response: {cleaned[:240]}")


class NineRouterClient:
    """OpenAI-compatible client targeting the local 9router proxy (default http://localhost:20128/v1)."""

    def __init__(
        self,
        base_url: str = "http://localhost:20128/v1",
        api_key: str = "9router",
        timeout: float = 90.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or "9router"
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def list_models(self, timeout: float = 5.0) -> list[ModelInfo]:
        url = f"{self.base_url}/models"
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(url, headers=self._headers())
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            raise NineRouterError(f"Failed to query 9router models at {url}: {exc}") from exc

        raw_items: list[Any] = []
        if isinstance(payload, dict) and isinstance(payload.get("data"), list):
            raw_items = payload["data"]
        elif isinstance(payload, list):
            raw_items = payload

        models: list[ModelInfo] = []
        seen: set[str] = set()
        for item in raw_items:
            if isinstance(item, str):
                mid, owner = item, "9router"
            elif isinstance(item, dict) and item.get("id"):
                mid = str(item["id"])
                owner = str(item.get("owned_by") or item.get("provider") or "9router")
            else:
                continue
            if mid not in seen:
                seen.add(mid)
                models.append(ModelInfo(id=mid, owned_by=owner))
        return models

    async def resolve_model(self, preferred_model: str = "") -> str:
        if preferred_model.strip():
            return preferred_model.strip()
        models = await self.list_models()
        if not models:
            raise NineRouterError(
                f"No models exposed by 9router at {self.base_url}/models. "
                "Connect at least one provider or combo in 9router."
            )
        return models[0].id

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        temperature: float = 0.3,
        max_tokens: int = 2400,
    ) -> str:
        url = f"{self.base_url}/chat/completions"
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    resp = await client.post(url, headers=self._headers(), json=body)
                    if resp.status_code >= 500 and attempt == 0:
                        last_error = NineRouterError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    choices = data.get("choices") or []
                    if not choices:
                        raise NineRouterError("9router returned empty choices")
                    content = choices[0].get("message", {}).get("content", "")
                    if isinstance(content, list):
                        # Handle multi-part content blocks
                        content = "".join(
                            part.get("text", "") for part in content if isinstance(part, dict)
                        )
                    return str(content)
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt == 0:
                    continue
        raise NineRouterError(f"9router chat completion failed at {url}: {last_error}")

    async def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        temperature: float = 0.25,
        max_tokens: int = 2400,
    ) -> Any:
        raw_text = await self.chat_completion(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return extract_json_payload(raw_text)
