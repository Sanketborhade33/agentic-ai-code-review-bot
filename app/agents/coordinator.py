"""Coordinator: dedupe, rank, and filter findings. It never invents findings."""

import logging

from pydantic import BaseModel, Field

from app.llm.client import LlmClient
from app.llm.prompts import COORDINATOR_PROMPT_V1
from app.schemas import SEVERITY_RANK, Finding

log = logging.getLogger(__name__)


class CoordinatorDecision(BaseModel):
    keep_ids: list[str] = Field(default_factory=list)
    summary: str = ""


def deduplicate(findings: list[Finding]) -> list[Finding]:
    """Keep the highest-severity, then highest-confidence finding among overlapping ones in a file."""
    ordered = sorted(findings, key=lambda f: (SEVERITY_RANK[f.severity], -f.confidence))
    kept: list[Finding] = []
    for cand in ordered:
        duplicate = any(
            k.file == cand.file and k.line_start <= cand.line_end and cand.line_start <= k.line_end
            for k in kept
        )
        if not duplicate:
            kept.append(cand)
    return kept


def filter_and_rank(findings: list[Finding], min_confidence: float) -> tuple[list[Finding], int]:
    """Drop low-confidence findings, dedupe, and sort by severity. Returns (kept, dropped_count)."""
    confident = [f for f in findings if f.confidence >= min_confidence]
    dropped = len(findings) - len(confident)
    ranked = sorted(deduplicate(confident), key=lambda f: (SEVERITY_RANK[f.severity], -f.confidence))
    return ranked, dropped


async def coordinate(
    llm: LlmClient, findings: list[Finding], min_confidence: float
) -> tuple[list[Finding], str, int]:
    """Filter, dedupe, rank, then ask the model for a summary. The model may only drop ids, never add."""
    ranked, dropped = filter_and_rank(findings, min_confidence)
    if not ranked:
        return [], "No issues found in the changed lines.", dropped
    payload = "\n".join(
        f"- id={f.id} agent={f.agent} severity={f.severity} file={f.file} "
        f"lines={f.line_start}-{f.line_end} title={f.title}"
        for f in ranked
    )
    decision = await llm.complete_json(COORDINATOR_PROMPT_V1, payload, CoordinatorDecision)
    if decision is None:
        return ranked, "Summary unavailable; findings listed below.", dropped
    allowed = {f.id for f in ranked}
    keep = set(decision.keep_ids) & allowed
    if not keep:
        # An empty or fully invalid keep list would hide real findings, so keep them all.
        keep = allowed
    return [f for f in ranked if f.id in keep], decision.summary, dropped
