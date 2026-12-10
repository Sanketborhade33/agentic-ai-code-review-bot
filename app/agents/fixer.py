# """Fixer: propose minimal unified-diff patches for high and critical findings only."""

# import logging
# import re

# from app.github.diff import DiffChunk
# from app.llm.client import LlmClient
# from app.llm.prompts import FIXER_PROMPT_V1
# from app.schemas import Finding, FixProposal, LlmFixSchema

# log = logging.getLogger(__name__)

# _HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", re.MULTILINE)


# def is_valid_unified_diff(diff: str, file: str) -> bool:
#     """Structural check: file headers and at least one hunk. Rejects prose answers."""
#     return f"--- a/{file}" in diff and f"+++ b/{file}" in diff and bool(_HUNK.search(diff))


# async def propose_fixes(
#     llm: LlmClient,
#     findings: list[Finding],
#     chunks: list[DiffChunk],
#     max_fixes: int,
# ) -> list[FixProposal]:
#     """Fix at most `max_fixes` high/critical findings. Output is a proposal only, never applied."""
#     targets = [f for f in findings if f.severity in ("critical", "high")][:max_fixes]
#     proposals: list[FixProposal] = []
#     for finding in targets:
#         context = "\n\n".join(c.text for c in chunks if c.file == finding.file)
#         user = (
#             f"Finding: {finding.title}\nSeverity: {finding.severity}\n"
#             f"Explanation: {finding.explanation}\nHint: {finding.suggested_fix_hint}\n"
#             f"File: {finding.file} lines {finding.line_start}-{finding.line_end}\n\n"
#             f"Diff context:\n{context}"
#         )
#         result = await llm.complete_json(FIXER_PROMPT_V1, user, LlmFixSchema)
#         if result is None:
#             continue
#         if not is_valid_unified_diff(result.unified_diff, finding.file):
#             log.warning("fixer returned a malformed diff", extra={"data": {"id": finding.id}})
#             continue
#         proposals.append(
#             FixProposal(
#                 finding_id=finding.id,
#                 file=finding.file,
#                 unified_diff=result.unified_diff,
#                 rationale=result.rationale,
#                 risk_note=result.risk_note,
#             )
#         )
#     return proposals




"""Fixer: propose minimal unified-diff patches for high and critical findings only."""

import logging
import re

from app.github.diff import DiffChunk
from app.llm.client import LlmClient
from app.llm.prompts import FIXER_PROMPT_V1
from app.schemas import Finding, FixProposal, LlmFixSchema

log = logging.getLogger(__name__)

_HUNK = re.compile(r"^@@", re.MULTILINE)


def clean_diff(text: str) -> str:
    """Strip code fences and any prose before the first '--- ' header."""
    text = re.sub(r"^```(?:diff)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
    idx = text.find("--- ")
    return text[idx:] if idx != -1 else text


def is_valid_unified_diff(diff: str, file: str) -> bool:
    """Structural check: a '---' and '+++' header naming the file, and at least one hunk."""
    has_headers = "--- " in diff and "+++ " in diff and file in diff
    return has_headers and bool(_HUNK.search(diff))


async def propose_fixes(
    llm: LlmClient,
    findings: list[Finding],
    chunks: list[DiffChunk],
    max_fixes: int,
) -> list[FixProposal]:
    """Fix at most `max_fixes` high/critical findings. Output is a proposal only, never applied."""
    targets = [f for f in findings if f.severity in ("critical", "high")][:max_fixes]
    proposals: list[FixProposal] = []
    for finding in targets:
        context = "\n\n".join(c.text for c in chunks if c.file == finding.file)
        user = (
            f"Finding: {finding.title}\nSeverity: {finding.severity}\n"
            f"Explanation: {finding.explanation}\nHint: {finding.suggested_fix_hint}\n"
            f"File: {finding.file} lines {finding.line_start}-{finding.line_end}\n\n"
            f"Diff context:\n{context}"
        )
        result = await llm.complete_json(FIXER_PROMPT_V1, user, LlmFixSchema)
        if result is None:
            continue
        diff = clean_diff(result.unified_diff)
        if not is_valid_unified_diff(diff, finding.file):
            log.warning(
                "fixer returned a malformed diff",
                extra={"data": {"id": finding.id, "raw": result.unified_diff[:600]}},
            )
            continue
        proposals.append(
            FixProposal(
                finding_id=finding.id,
                file=finding.file,
                unified_diff=diff,
                rationale=result.rationale,
                risk_note=result.risk_note,
            )
        )
    return proposals