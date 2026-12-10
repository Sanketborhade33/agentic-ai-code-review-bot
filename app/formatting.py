"""Markdown PR comment builder. One comment per review; fixes are collapsed under <details>."""

from app.schemas import Finding, FixProposal, ReviewResult

SEVERITY_BADGE = {
    "critical": "🛑 critical",
    "high": "🔴 high",
    "medium": "🟠 medium",
    "low": "🟡 low",
}
MARKER = "<!-- code-review-bot -->"


def _cell(text: str) -> str:
    """Keep table cells single-line and escape pipes."""
    return " ".join(text.split()).replace("|", "\\|")


def _location(f: Finding) -> str:
    if f.line_start == f.line_end:
        return f"`{f.file}:{f.line_start}`"
    return f"`{f.file}:{f.line_start}-{f.line_end}`"


def _fix_section(fix: FixProposal, findings: list[Finding]) -> list[str]:
    title = next((f.title for f in findings if f.id == fix.finding_id), fix.finding_id)
    return [
        "",
        "<details>",
        f"<summary>🔧 Proposed fix: {_cell(title)} (`{fix.file}`)</summary>",
        "",
        fix.rationale,
        "",
        "```diff",
        fix.unified_diff.rstrip(),
        "```",
        f"**Risk:** {fix.risk_note or 'not assessed'}",
        "",
        "</details>",
    ]


def render_comment(result: ReviewResult, head_sha: str) -> str:
    lines = [MARKER, "## 🤖 Code Review Bot", "", result.summary or "Review complete.", ""]
    if not result.findings:
        lines.append("No findings above the confidence threshold.")
    else:
        lines += ["| Severity | Agent | Location | Issue |", "|---|---|---|---|"]
        for f in result.findings:
            lines.append(
                f"| {SEVERITY_BADGE[f.severity]} | {f.agent} | {_location(f)} | "
                f"{_cell(f.title)} (conf {f.confidence:.2f}) |"
            )
        for f in result.findings:
            lines.append("")
            lines.append(f"- **{_cell(f.title)}**: {_cell(f.explanation)}")
    for fix in result.fixes:
        lines += _fix_section(fix, result.findings)
    stats = result.stats
    lines += [
        "",
        f"<sub>commit {head_sha[:7]} · {len(result.findings)} findings · "
        f"{result.dropped_low_confidence} low-confidence dropped · "
        f"{stats.llm_calls} LLM calls · {stats.prompt_tokens + stats.completion_tokens} tokens · "
        "fixes are proposals only and are never committed</sub>",
    ]
    return "\n".join(lines)
