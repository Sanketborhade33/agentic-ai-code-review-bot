"""Send a signed pull_request webhook to a local server, to test without a real GitHub repo.

Usage: uv run python scripts/send_test_webhook.py
Reads GITHUB_WEBHOOK_SECRET from .env or the environment.
"""

import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

import httpx


def load_secret() -> str:
    secret = os.environ.get("GITHUB_WEBHOOK_SECRET")
    env_file = Path(".env")
    if not secret and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("GITHUB_WEBHOOK_SECRET="):
                secret = line.split("=", 1)[1].strip()
    if not secret:
        sys.exit("GITHUB_WEBHOOK_SECRET not found in environment or .env")
    return secret


def main() -> None:
    secret = load_secret()
    payload = {
        "action": "opened",
        "number": int(os.environ.get("TEST_PR", "1")),
        "repository": {"full_name": os.environ.get("TEST_REPO", "octocat/hello-world")},
        "pull_request": {
            "number": int(os.environ.get("TEST_PR", "1")),
            "draft": False,
            "head": {"sha": "0123456789abcdef0123456789abcdef01234567"},
        },
    }
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    resp = httpx.post(
        "http://localhost:8000/webhook/github",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": signature,
        },
        timeout=10,
    )
    print(resp.status_code, resp.text)


if __name__ == "__main__":
    main()
