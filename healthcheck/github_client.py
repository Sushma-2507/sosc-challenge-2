"""GitHub REST API client for public repositories.

Only the public GitHub REST API is used, so no login is required. An optional
GITHUB_TOKEN environment variable raises the API rate limit from 60 to 5,000
requests per hour.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote, urlparse

import requests

API_BASE = "https://api.github.com"
DEFAULT_TIMEOUT = 10

# GitHub usernames: letters, digits and hyphens, 1-39 chars, not starting or
# ending with a hyphen. Repository names allow dots and underscores too.
_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


class GitHubError(Exception):
    """Base class for errors whose message is safe to show to the user."""


class InvalidRepoError(GitHubError):
    """The text entered is not a usable GitHub repository reference."""


class RepoNotFoundError(GitHubError):
    """The repository does not exist, is private, or was deleted."""


class RateLimitError(GitHubError):
    """The GitHub API rate limit was reached."""

    def __init__(self, reset_at: datetime | None = None) -> None:
        self.reset_at = reset_at
        if reset_at is not None:
            local_time = reset_at.astimezone().strftime("%H:%M")
            message = f"GitHub's request limit was reached. Try again at {local_time}."
        else:
            message = (
                "GitHub's request limit was reached. "
                "Please try again in a few minutes."
            )
        super().__init__(message)


class GitHubUnavailableError(GitHubError):
    """GitHub could not be reached, or GitHub had a server problem."""


def _split_path(path: str) -> list[str]:
    path = path.split("?", 1)[0].split("#", 1)[0]
    return [part for part in path.split("/") if part]


def parse_repo_input(raw: str) -> tuple[str, str]:
    """Turn a pasted GitHub link or ``owner/repo`` text into (owner, repo).

    Raises InvalidRepoError with a beginner-friendly message when the input
    is not a valid GitHub repository reference.
    """
    text = (raw or "").strip()
    if not text:
        raise InvalidRepoError(
            "Please enter a GitHub repository link, for example "
            "https://github.com/owner/repo"
        )

    if text.lower().startswith("git@github.com:"):
        parts = _split_path(text.split(":", 1)[1])
    elif "://" in text or text.lower().startswith(("github.com/", "www.github.com/")):
        candidate = text if "://" in text else f"https://{text}"
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
        if parsed.scheme.lower() not in ("http", "https") or host not in (
            "github.com",
            "www.github.com",
        ):
            raise InvalidRepoError(
                "Only GitHub repositories are supported. Paste a link like "
                "https://github.com/owner/repo"
            )
        parts = _split_path(parsed.path)
    else:
        parts = _split_path(text)

    if len(parts) < 2:
        raise InvalidRepoError(
            "That doesn't look like a GitHub repository link. It should look like "
            "https://github.com/owner/repo"
        )

    owner, repo = parts[0], parts[1]
    if repo.lower().endswith(".git"):
        repo = repo[:-4]

    if not _OWNER_RE.fullmatch(owner):
        raise InvalidRepoError(
            f"'{owner}' doesn't look like a valid GitHub username or organization."
        )
    if repo in (".", "..") or not _REPO_RE.fullmatch(repo):
        raise InvalidRepoError(f"'{repo}' doesn't look like a valid repository name.")
    return owner, repo


def _is_rate_limited(response: requests.Response) -> bool:
    if response.headers.get("X-RateLimit-Remaining") == "0":
        return True
    if response.status_code == 429:
        return True
    try:
        payload = response.json()
    except ValueError:
        return False
    message = str(payload.get("message", "")).lower() if isinstance(payload, dict) else ""
    return "rate limit" in message


def _parse_reset_time(response: requests.Response) -> datetime | None:
    reset_header = response.headers.get("X-RateLimit-Reset")
    if reset_header and reset_header.isdigit():
        return datetime.fromtimestamp(int(reset_header), tz=timezone.utc)
    retry_after = response.headers.get("Retry-After")
    if retry_after and retry_after.isdigit():
        return datetime.now(timezone.utc) + timedelta(seconds=int(retry_after))
    return None


class GitHubClient:
    """Small wrapper around the public GitHub REST API."""

    def __init__(
        self,
        token: str | None = None,
        timeout: int = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
    ) -> None:
        self.timeout = timeout
        self.session = session if session is not None else requests.Session()
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "repo-health-checker",
        }
        token = token if token is not None else os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.session.headers.update(headers)

    def _get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        allow_statuses: tuple[int, ...] = (),
    ) -> requests.Response | None:
        """GET a GitHub API path.

        Returns None when the status code is listed in ``allow_statuses``
        (for example 404 for a missing README). Every other error status is
        converted into a friendly GitHubError.
        """
        try:
            response = self.session.get(
                f"{API_BASE}{path}",
                params=params,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise GitHubUnavailableError(
                "Couldn't reach GitHub. Check your internet connection and try again."
            ) from exc
        if response.status_code in allow_statuses:
            return None
        self._raise_for_status(response)
        return response

    @staticmethod
    def _json(response: requests.Response) -> Any:
        try:
            return response.json()
        except ValueError as exc:
            raise GitHubError("GitHub returned an unexpected response.") from exc

    @staticmethod
    def _raise_for_status(response: requests.Response) -> None:
        status = response.status_code
        if 200 <= status < 300:
            return
        if status == 404:
            raise RepoNotFoundError(
                "Repository not found. Check the link, or it may be private or deleted."
            )
        if status in (403, 429):
            if _is_rate_limited(response):
                raise RateLimitError(_parse_reset_time(response))
            raise GitHubError(
                f"GitHub refused the request (HTTP {status}). Try again later."
            )
        if status >= 500:
            raise GitHubUnavailableError(
                "GitHub is having trouble right now (server error). "
                "Please try again shortly."
            )
        raise GitHubError(f"GitHub returned an unexpected response (HTTP {status}).")

    def get_repo(self, owner: str, repo: str) -> dict[str, Any]:
        """Return GitHub's metadata dictionary for a public repository."""
        response = self._get(f"/repos/{owner}/{repo}")
        assert response is not None
        data = self._json(response)
        if not isinstance(data, dict):
            raise GitHubError("GitHub returned an unexpected response.")
        return data

    def get_readme(self, owner: str, repo: str) -> str | None:
        """Return the raw README text, or None if the repository has no README."""
        response = self._get(
            f"/repos/{owner}/{repo}/readme",
            headers={"Accept": "application/vnd.github.raw+json"},
            allow_statuses=(404,),
        )
        if response is None:
            return None
        return response.text

    def get_tree(self, owner: str, repo: str, ref: str) -> dict[str, Any] | None:
        """Return GitHub's recursive file tree for a branch, or None if unavailable."""
        response = self._get(
            f"/repos/{owner}/{repo}/git/trees/{quote(ref, safe='')}",
            params={"recursive": "1"},
            allow_statuses=(404, 409),
        )
        if response is None:
            return None
        data = self._json(response)
        if not isinstance(data, dict):
            raise GitHubError("GitHub returned an unexpected response.")
        return data

    def get_open_issues(self, owner: str, repo: str) -> list[dict[str, Any]]:
        """Return up to 100 open issues, most recently updated first."""
        response = self._get(
            f"/repos/{owner}/{repo}/issues",
            params={
                "state": "open",
                "sort": "updated",
                "direction": "desc",
                "per_page": 100,
            },
        )
        assert response is not None
        data = self._json(response)
        if not isinstance(data, list):
            raise GitHubError("GitHub returned an unexpected response.")
        return [item for item in data if isinstance(item, dict)]

    def get_recent_commits(
        self, owner: str, repo: str, since: datetime
    ) -> list[dict[str, Any]]:
        """Return up to 100 commits on the default branch since a given time."""
        since_text = since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        response = self._get(
            f"/repos/{owner}/{repo}/commits",
            params={"since": since_text, "per_page": 100},
            allow_statuses=(404, 409),
        )
        if response is None:
            return []
        data = self._json(response)
        if not isinstance(data, list):
            raise GitHubError("GitHub returned an unexpected response.")
        return [item for item in data if isinstance(item, dict)]
