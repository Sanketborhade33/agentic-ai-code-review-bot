"""LangGraph pipeline: chunk -> 3 reviewers in parallel -> coordinator -> fixer."""

import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.coordinator import coordinate
from app.agents.fixer import propose_fixes
from app.agents.reviewers import security_agent, style_agent, tests_agent
from app.github.diff import DiffChunk, chunk_diff
from app.llm.client import LlmClient
from app.schemas import Finding, FixProposal, ReviewResult, RunStats

ReviewerFn = Callable[..., Awaitable[list[Finding]]]


def _merge(left: list[Finding], right: list[Finding]) -> list[Finding]:
    """Reducer: concatenates findings from the parallel reviewer branches."""
    return left + right


class ReviewState(TypedDict, total=False):
    diff: str
    chunk_budget: int
    min_confidence: float
    max_fixes: int
    guidelines: str
    chunks: list[DiffChunk]
    findings: Annotated[list[Finding], _merge]
    kept: list[Finding]
    summary: str
    dropped: int
    fixes: list[FixProposal]


def build_graph(llm: LlmClient) -> Any:
    """Compile the graph. Nodes close over `llm`, so prod and tests share the same wiring."""

    async def chunk_node(state: ReviewState) -> dict[str, Any]:
        return {"chunks": chunk_diff(state["diff"], state["chunk_budget"])}

    def reviewer_node(fn: ReviewerFn) -> Callable[[ReviewState], Awaitable[dict[str, Any]]]:
        async def node(state: ReviewState) -> dict[str, Any]:
            return {"findings": await fn(llm, state["chunks"], state.get("guidelines", ""))}

        return node

    async def coordinator_node(state: ReviewState) -> dict[str, Any]:
        kept, summary, dropped = await coordinate(llm, state["findings"], state["min_confidence"])
        return {"kept": kept, "summary": summary, "dropped": dropped}

    async def fixer_node(state: ReviewState) -> dict[str, Any]:
        fixes = await propose_fixes(llm, state["kept"], state["chunks"], state["max_fixes"])
        return {"fixes": fixes}

    builder = StateGraph(ReviewState)
    builder.add_node("chunk", chunk_node)
    builder.add_node("security", reviewer_node(security_agent))
    builder.add_node("tests", reviewer_node(tests_agent))
    builder.add_node("style", reviewer_node(style_agent))
    builder.add_node("coordinator", coordinator_node)
    builder.add_node("fixer", fixer_node)
    builder.add_edge(START, "chunk")
    for name in ("security", "tests", "style"):
        builder.add_edge("chunk", name)  # fan-out: reviewers run in the same superstep
        builder.add_edge(name, "coordinator")  # fan-in: coordinator runs after all three
    builder.add_edge("coordinator", "fixer")
    builder.add_edge("fixer", END)
    return builder.compile()


async def run_review(
    llm: LlmClient,
    diff: str,
    *,
    chunk_budget: int = 6000,
    min_confidence: float = 0.5,
    max_fixes: int = 3,
    guidelines: str = "",
) -> ReviewResult:
    """Run the pipeline and return a ReviewResult. Token stats are the delta on the shared LlmClient."""
    graph = build_graph(llm)
    start = time.perf_counter()
    before_prompt = llm.usage.prompt_tokens
    before_completion = llm.usage.completion_tokens
    before_calls = llm.usage.calls
    out = await graph.ainvoke(
        {
            "diff": diff,
            "chunk_budget": chunk_budget,
            "min_confidence": min_confidence,
            "max_fixes": max_fixes,
            "guidelines": guidelines,
            "findings": [],
        }
    )
    return ReviewResult(
        findings=out.get("kept", []),
        fixes=out.get("fixes", []),
        summary=out.get("summary", ""),
        dropped_low_confidence=out.get("dropped", 0),
        stats=RunStats(
            prompt_tokens=llm.usage.prompt_tokens - before_prompt,
            completion_tokens=llm.usage.completion_tokens - before_completion,
            llm_calls=llm.usage.calls - before_calls,
            latency_s=time.perf_counter() - start,
        ),
    )
