"""FastAPI app: /health and /webhook/github. Reviews run in a background task, so the webhook returns 202 at once."""

import json
import logging
import sqlite3
import uuid
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from app.config import Settings, get_settings
from app.formatting import render_comment
from app.github.client import GitHubClient
from app.github.diff import chunk_diff
from app.github.webhook import PullRequestEvent, SignatureError, parse_pull_request, verify_signature
from app.graph.review_graph import run_review
from app.llm.client import LlmClient
from app.logging_utils import configure_logging, log_event, request_id_var

log = logging.getLogger(__name__)


class ReviewLedger:
    """SQLite record of reviewed (repo, PR, commit SHA) tuples, for idempotent re-delivery."""

    def __init__(self, path: str) -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS reviewed (repo TEXT, pr INTEGER, sha TEXT, "
            "PRIMARY KEY (repo, pr, sha))"
        )
        self._db.commit()

    def seen(self, repo: str, pr: int, sha: str) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM reviewed WHERE repo=? AND pr=? AND sha=?", (repo, pr, sha)
        ).fetchone()
        return row is not None

    def mark(self, repo: str, pr: int, sha: str) -> None:
        self._db.execute("INSERT OR IGNORE INTO reviewed VALUES (?, ?, ?)", (repo, pr, sha))
        self._db.commit()


class AppState:
    """Holds long-lived dependencies. Created in lifespan so tests can replace them."""

    settings: Settings
    llm: LlmClient
    github: GitHubClient
    ledger: ReviewLedger


state = AppState()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    state.settings = settings
    state.llm = LlmClient.from_settings(settings)
    state.github = GitHubClient(settings.github_token or "")
    state.ledger = ReviewLedger(settings.ledger_path)
    yield
    await state.github.aclose()


app = FastAPI(title="Code Review Bot", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


async def process_pull_request(pr: PullRequestEvent, request_id: str) -> None:
    """Background job: fetch diff, run the review graph, post one comment, record the SHA."""
    token = request_id_var.set(request_id)
    try:
        diff = await state.github.get_pr_diff(pr.repo, pr.number)
        chunks = chunk_diff(diff, state.settings.chunk_token_budget)
        if not chunks:
            log_event(log, "no reviewable changes", repo=pr.repo, pr=pr.number)
            state.ledger.mark(pr.repo, pr.number, pr.head_sha)
            return
        result = await run_review(
            state.llm,
            diff,
            chunk_budget=state.settings.chunk_token_budget,
            min_confidence=state.settings.min_confidence,
            max_fixes=state.settings.max_fixes,
        )
        await state.github.post_comment(pr.repo, pr.number, render_comment(result, pr.head_sha))
        state.ledger.mark(pr.repo, pr.number, pr.head_sha)
        log_event(
            log,
            "review posted",
            repo=pr.repo,
            pr=pr.number,
            sha=pr.head_sha,
            findings=len(result.findings),
            fixes=len(result.fixes),
        )
    except Exception:
        # A failed review must not leave the process in a bad state. Logged; the next push retries.
        log.exception("review failed", extra={"data": {"repo": pr.repo, "pr": pr.number}})
    finally:
        request_id_var.reset(token)


@app.post("/webhook/github", status_code=202)
async def github_webhook(
    request: Request,
    background: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
) -> Response:
    body = await request.body()
    try:
        verify_signature(state.settings.github_webhook_secret, body, x_hub_signature_256)
    except SignatureError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from None
    payload = json.loads(body or b"{}")
    pr = parse_pull_request(x_github_event or "", payload)
    if pr is None:
        return JSONResponse({"status": "ignored"}, status_code=200)
    if pr.draft and state.settings.skip_drafts:
        return JSONResponse({"status": "skipped", "reason": "draft"}, status_code=200)
    if state.ledger.seen(pr.repo, pr.number, pr.head_sha):
        return JSONResponse({"status": "skipped", "reason": "already reviewed"}, status_code=200)
    request_id = f"{pr.repo}#{pr.number}@{pr.head_sha[:7]}-{uuid.uuid4().hex[:6]}"
    background.add_task(process_pull_request, pr, request_id)
    return JSONResponse({"status": "accepted", "request_id": request_id}, status_code=202)
