"""Minimal async GitHub REST client: fetch PR diff and post the single review comment."""

import httpx

API = "https://api.github.com"


class GitHubClient:
    def __init__(self, token: str, http: httpx.AsyncClient | None = None) -> None:
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        self._http = http or httpx.AsyncClient(timeout=30.0)

    async def get_pr_diff(self, repo: str, number: int) -> str:
        resp = await self._http.get(
            f"{API}/repos/{repo}/pulls/{number}",
            headers={**self._headers, "Accept": "application/vnd.github.v3.diff"},
        )
        resp.raise_for_status()
        return resp.text

    async def post_comment(self, repo: str, number: int, body: str) -> None:
        resp = await self._http.post(
            f"{API}/repos/{repo}/issues/{number}/comments",
            headers=self._headers,
            json={"body": body},
        )
        resp.raise_for_status()

    async def aclose(self) -> None:
        await self._http.aclose()
