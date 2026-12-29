"""Collect the raw facts about a GitHub repository that the checks need.

One collection costs five GitHub API calls (metadata, README, file tree,
open issues, recent commits). Results are cached in memory for a few minutes
so checking the same repository again is instant and does not spend more of
the rate limit.
"""

from __future__ import annotations

import copy
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from healthcheck.github_client import GitHubClient

RECENT_WINDOW_DAYS = 90
COMMITS_PAGE_SIZE = 100
CACHE_TTL_SECONDS = 300  # 5 minutes

# (owner, repo) in lowercase -> (monotonic expiry time, facts)
_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}


def clear_cache() -> None:
    """Forget all cached results (useful in tests)."""
    _cache.clear()


def _to_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _as_int(value: Any, default: int = 0) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _license_name(repo_data: dict[str, Any]) -> str | None:
    info = repo_data.get("license")
    if not isinstance(info, dict):
        return None
    spdx = info.get("spdx_id")
    if spdx and spdx != "NOASSERTION":
        return spdx
    return info.get("name")


def _normalize_repo(
    repo_data: dict[str, Any], owner: str, repo: str
) -> dict[str, Any]:
    topics = repo_data.get("topics")
    return {
        "owner": owner,
        "name": repo,
        "full_name": repo_data.get("full_name") or f"{owner}/{repo}",
        "html_url": repo_data.get("html_url") or f"https://github.com/{owner}/{repo}",
        "description": repo_data.get("description") or "",
        "archived": bool(repo_data.get("archived")),
        "stargazers_count": _as_int(repo_data.get("stargazers_count")),
        "forks_count": _as_int(repo_data.get("forks_count")),
        "open_issues_count": _as_int(repo_data.get("open_issues_count")),
        "language": repo_data.get("language") or "",
        "default_branch": repo_data.get("default_branch") or "main",
        "pushed_at": repo_data.get("pushed_at"),
        "created_at": repo_data.get("created_at"),
        "size_kb": _as_int(repo_data.get("size")),
        "license": _license_name(repo_data),
        "topics": [t for t in topics if isinstance(t, str)]
        if isinstance(topics, list)
        else [],
        "is_fork": bool(repo_data.get("fork")),
    }


def _normalize_readme(text: str | None) -> dict[str, Any]:
    if text is None:
        return {"exists": False, "length": 0, "text": ""}
    return {"exists": True, "length": len(text.strip()), "text": text}


def _normalize_tree(tree_data: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(tree_data, dict):
        return {"available": False, "truncated": False, "paths": []}
    paths: list[str] = []
    entries = tree_data.get("tree")
    if isinstance(entries, list):
        for entry in entries:
            # Only files (blobs). Folders have type "tree" and empty folders
            # cannot exist in Git anyway.
            if (
                isinstance(entry, dict)
                and entry.get("type") == "blob"
                and isinstance(entry.get("path"), str)
            ):
                paths.append(entry["path"])
    return {
        "available": True,
        "truncated": bool(tree_data.get("truncated")),
        "paths": paths,
    }


def _normalize_issues(raw_issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for item in raw_issues:
        if not isinstance(item, dict) or "pull_request" in item:
            # GitHub's issues endpoint also returns pull requests; skip them.
            continue
        labels = item.get("labels")
        names: list[str] = []
        if isinstance(labels, list):
            for label in labels:
                if isinstance(label, dict) and isinstance(label.get("name"), str):
                    names.append(label["name"])
                elif isinstance(label, str):
                    names.append(label)
        issues.append(
            {
                "number": item.get("number"),
                "title": item.get("title") or "",
                "html_url": item.get("html_url") or "",
                "labels": names,
                "created_at": item.get("created_at"),
                "updated_at": item.get("updated_at"),
                "comments": _as_int(item.get("comments")),
            }
        )
    return issues


def collect_facts(
    owner: str,
    repo: str,
    client: GitHubClient | None = None,
    *,
    use_cache: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Gather all facts about a public repository in five API calls.

    ``use_cache=False`` skips reading the cache and fetches fresh data, but the
    fresh facts still replace the cached entry so later calls (including the
    optional AI summary) see the same new snapshot instead of the older one.
    """
    key = (owner.lower(), repo.lower())
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    if use_cache:
        entry = _cache.get(key)
        if entry is not None and entry[0] > time.monotonic():
            return copy.deepcopy(entry[1])

    client = client or GitHubClient()

    repo_data = client.get_repo(owner, repo)
    repo_facts = _normalize_repo(repo_data, owner, repo)

    readme_text = client.get_readme(owner, repo)
    tree_data = client.get_tree(owner, repo, repo_facts["default_branch"])
    raw_issues = client.get_open_issues(owner, repo)
    cutoff = now - timedelta(days=RECENT_WINDOW_DAYS)
    raw_commits = client.get_recent_commits(owner, repo, since=cutoff)

    facts: dict[str, Any] = {
        "fetched_at": _to_iso(now),
        "repo": repo_facts,
        "readme": _normalize_readme(readme_text),
        "tree": _normalize_tree(tree_data),
        "issues": _normalize_issues(raw_issues),
        "commits": {
            "recent_count": len(raw_commits),
            "window_days": RECENT_WINDOW_DAYS,
            "capped": len(raw_commits) >= COMMITS_PAGE_SIZE,
        },
    }

    # Always remember the newest facts: a fresh fetch (use_cache=False) should
    # update the cache, not leave an older snapshot behind. Store a copy so
    # callers cannot accidentally change cached facts.
    _cache[key] = (time.monotonic() + CACHE_TTL_SECONDS, copy.deepcopy(facts))
    return facts
