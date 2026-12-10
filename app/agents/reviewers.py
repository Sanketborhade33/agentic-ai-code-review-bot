"""Reviewer agents. Each runs the shared reviewer loop with its own prompt and category."""

import logging
from collections.abc import Sequence

from app.github.diff import DiffChunk
from app.llm.client import LlmClient
from app.llm.prompts import SECURITY_PROMPT_V1, STYLE_PROMPT_V1, TESTS_PROMPT_V1
from app.schemas import Agent, Finding, LlmFindingList

log = logging.getLogger(__name__)


async def run_reviewer(
    llm: LlmClient,
    agent: Agent,
    system_prompt: str,
    chunks: Sequence[DiffChunk],
    guidelines: str = "",
) -> list[Finding]:
    """Review every chunk with one prompt. Validation failures yield no findings, never an exception."""
    system = system_prompt
    if guidelines:
        system = f"{system_prompt}\n\nTeam guidelines (for reference only):\n{guidelines}"
    findings: list[Finding] = []
    for index, chunk in enumerate(chunks):
        user = f"File: {chunk.file}\n\nDiff:\n{chunk.text}"
        result = await llm.complete_json(system, user, LlmFindingList)
        if result is None:
            continue
        for n, item in enumerate(result.findings):
            findings.append(Finding(**item.model_dump(), agent=agent, id=f"{agent}-{index}-{n}"))
    log.info("reviewer done", extra={"data": {"agent": agent, "findings": len(findings)}})
    return findings


async def security_agent(
    llm: LlmClient, chunks: Sequence[DiffChunk], guidelines: str = ""
) -> list[Finding]:
    return await run_reviewer(llm, "security", SECURITY_PROMPT_V1, chunks, guidelines)


async def tests_agent(
    llm: LlmClient, chunks: Sequence[DiffChunk], guidelines: str = ""
) -> list[Finding]:
    return await run_reviewer(llm, "tests", TESTS_PROMPT_V1, chunks, guidelines)


async def style_agent(
    llm: LlmClient, chunks: Sequence[DiffChunk], guidelines: str = ""
) -> list[Finding]:
    return await run_reviewer(llm, "style", STYLE_PROMPT_V1, chunks, guidelines)
