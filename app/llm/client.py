"""Groq (OpenAI-compatible) client with retries, JSON extraction, and schema validation."""

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.llm.prompts import REPAIR_SUFFIX_V1

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0
    latency_s: float = 0.0

    def add(self, other: "Usage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.calls += other.calls
        self.latency_s += other.latency_s


@dataclass
class LlmClient:
    """Thin wrapper: `complete_json` returns a validated model or None (never raises on bad output)."""

    client: Any  # AsyncOpenAI-compatible; typed loosely so tests can inject a fake
    model: str
    max_attempts: int = 3
    usage: Usage = field(default_factory=Usage)

    @classmethod
    def from_settings(cls, settings: Settings) -> "LlmClient":
        client = AsyncOpenAI(api_key=settings.groq_api_key, base_url=settings.groq_base_url)
        return cls(client=client, model=settings.groq_model)

    async def _chat(self, system: str, user: str) -> str:
        """Call the API with exponential backoff on transient errors."""
        delay = 1.0
        for attempt in range(1, self.max_attempts + 1):
            start = time.perf_counter()
            try:
                resp = await self.client.chat.completions.create(
                    model=self.model,
                    temperature=0.0,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                )
            except Exception as exc:  # network, rate limit, 5xx: retry with backoff
                if attempt == self.max_attempts:
                    raise
                log.warning("llm call failed, retrying", extra={"data": {"error": str(exc)}})
                await asyncio.sleep(delay)
                delay *= 2
                continue
            self.usage.latency_s += time.perf_counter() - start
            self.usage.calls += 1
            if resp.usage is not None:
                self.usage.prompt_tokens += resp.usage.prompt_tokens
                self.usage.completion_tokens += resp.usage.completion_tokens
            return resp.choices[0].message.content or ""
        raise RuntimeError("unreachable")

    async def complete_json(self, system: str, user: str, schema: type[T]) -> T | None:
        """Ask for JSON matching `schema`. One repair retry with the validation error. Returns None on failure."""
        try:
            raw = await self._chat(system, user)
        except Exception:
            log.exception("llm call failed permanently")
            return None
        try:
            return parse_model(raw, schema)
        except (ValueError, ValidationError) as err:
            log.warning("invalid llm json, retrying once", extra={"data": {"error": str(err)[:500]}})
            repair = REPAIR_SUFFIX_V1.format(error=str(err)[:1000])
            try:
                raw = await self._chat(system, f"{user}\n\n{repair}")
                return parse_model(raw, schema)
            except Exception as err2:
                log.error("llm output still invalid, dropping", extra={"data": {"error": str(err2)[:500]}})
                return None


def extract_json(raw: str) -> Any:
    """Parse JSON from model output, tolerating code fences and leading/trailing prose."""
    text = _FENCE.sub("", raw).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object found in model output") from None
        return json.loads(text[start : end + 1])


def parse_model(raw: str, schema: type[T]) -> T:
    return schema.model_validate(extract_json(raw))
