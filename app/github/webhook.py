"""GitHub webhook signature verification and event parsing."""

import hashlib
import hmac
from dataclasses import dataclass

HANDLED_ACTIONS = {"opened", "synchronize", "reopened"}


class SignatureError(Exception):
    pass


def verify_signature(secret: str, body: bytes, signature_header: str | None) -> None:
    """Raise SignatureError unless X-Hub-Signature-256 matches the HMAC-SHA256 of the body."""
    if not signature_header:
        raise SignatureError("missing X-Hub-Signature-256 header")
    prefix = "sha256="
    if not signature_header.startswith(prefix):
        raise SignatureError("signature must start with sha256=")
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_header[len(prefix) :]):
        raise SignatureError("signature mismatch")


@dataclass(frozen=True)
class PullRequestEvent:
    repo: str  # owner/name
    number: int
    action: str
    head_sha: str
    draft: bool


def parse_pull_request(event: str, payload: dict[str, object]) -> PullRequestEvent | None:
    """Return a PullRequestEvent for handled PR actions, or None for anything else."""
    if event != "pull_request":
        return None
    action = str(payload.get("action", ""))
    if action not in HANDLED_ACTIONS:
        return None
    pr = payload["pull_request"]
    repo = payload["repository"]
    assert isinstance(pr, dict) and isinstance(repo, dict)
    head = pr["head"]
    assert isinstance(head, dict)
    return PullRequestEvent(
        repo=str(repo["full_name"]),
        number=int(pr["number"]),  # type: ignore[arg-type]
        action=action,
        head_sha=str(head["sha"]),
        draft=bool(pr.get("draft", False)),
    )
