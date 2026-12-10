"""Pydantic data contracts shared by agents, the graph, and the formatter.

`Llm*` models describe what the model must return. `Finding` and `FixProposal` add
identifiers that the code assigns, so the model never sets them.
"""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

Agent = Literal["security", "tests", "style"]
Severity = Literal["critical", "high", "medium", "low"]

SEVERITY_RANK: dict[str, int] = {"critical": 0, "high": 1, "medium": 2, "low": 3}


class LlmFinding(BaseModel):
    file: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    severity: Severity
    confidence: float = Field(ge=0.0, le=1.0)
    title: str = Field(min_length=3, max_length=200)
    explanation: str = Field(min_length=1)
    suggested_fix_hint: str = ""

    @model_validator(mode="after")
    def _check_line_order(self) -> "LlmFinding":
        if self.line_end < self.line_start:
            raise ValueError("line_end must be >= line_start")
        return self


class LlmFindingList(BaseModel):
    """Output contract for a reviewer agent."""

    findings: list[LlmFinding] = Field(default_factory=list)


class LlmFixSchema(BaseModel):
    """Output contract for the fixer agent."""

    unified_diff: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    risk_note: str = ""


class Finding(LlmFinding):
    id: str
    agent: Agent


class FixProposal(LlmFixSchema):
    finding_id: str
    file: str


class RunStats(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    llm_calls: int = 0
    latency_s: float = 0.0


class ReviewResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    fixes: list[FixProposal] = Field(default_factory=list)
    summary: str = ""
    dropped_low_confidence: int = 0
    stats: RunStats = Field(default_factory=RunStats)
