"""Tests for the fact collector (no real network calls)."""

from datetime import datetime, timedelta, timezone

import pytest

from healthcheck import collector
from healthcheck.collector import (
    CACHE_TTL_SECONDS,
    RECENT_WINDOW_DAYS,
    clear_cache,
    collect_facts,
)

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)

# Sentinel so that passing None (for example tree=None for an empty repo)
# is different from not passing the argument at all.
_UNSET = object()


class FakeClient:
    """Stands in for GitHubClient and records how it is called."""

    def __init__(
        self,
        repo_data=None,
        readme="# Readme",
        tree=_UNSET,
        issues=_UNSET,
        commits=_UNSET,
    ):
        self.repo_data = (
            repo_data
            if repo_data is not None
            else {
                "full_name": "octo/demo",
                "html_url": "https://github.com/octo/demo",
                "description": "A demo project",
                "archived": False,
                "stargazers_count": 120,
                "forks_count": 15,
                "open_issues_count": 7,
                "language": "Python",
                "default_branch": "trunk",
                "pushed_at": "2026-12-20T10:00:00Z",
                "created_at": "2024-01-01T00:00:00Z",
                "size": 250,
                "license": {"spdx_id": "MIT", "name": "MIT License"},
                "topics": ["cli", "tool"],
                "fork": False,
            }
        )
        self.readme = readme
        self.tree = (
            {
                "truncated": False,
                "tree": [
                    {"path": "README.md", "type": "blob"},
                    {"path": "src", "type": "tree"},
                    {"path": "src/app.py", "type": "blob"},
                    {"path": "tests", "type": "tree"},
                    {"path": "tests/test_app.py", "type": "blob"},
                ],
            }
            if tree is _UNSET
            else tree
        )
        self.issues = (
            [
                {
                    "number": 12,
                    "title": "Add docs",
                    "html_url": "https://github.com/octo/demo/issues/12",
                    "labels": [{"name": "good first issue"}, {"name": "docs"}],
                    "created_at": "2026-11-01T00:00:00Z",
                    "updated_at": "2026-12-20T00:00:00Z",
                    "comments": 3,
                },
                {
                    "number": 13,
                    "title": "A pull request",
                    "html_url": "https://github.com/octo/demo/pull/13",
                    "labels": [],
                    "created_at": "2026-12-01T00:00:00Z",
                    "updated_at": "2026-12-01T00:00:00Z",
                    "pull_request": {"url": "https://api.github.com/example"},
                },
            ]
            if issues is _UNSET
            else issues
        )
        self.commits = (
            [{"sha": "a"}, {"sha": "b"}, {"sha": "c"}]
            if commits is _UNSET
            else commits
        )
        self.calls = []

    def get_repo(self, owner, repo):
        self.calls.append(("repo", owner, repo))
        return self.repo_data

    def get_readme(self, owner, repo):
        self.calls.append(("readme", owner, repo))
        return self.readme

    def get_tree(self, owner, repo, ref):
        self.calls.append(("tree", owner, repo, ref))
        return self.tree

    def get_open_issues(self, owner, repo):
        self.calls.append(("issues", owner, repo))
        return self.issues

    def get_recent_commits(self, owner, repo, since):
        self.calls.append(("commits", owner, repo, since))
        return self.commits


@pytest.fixture(autouse=True)
def empty_cache():
    clear_cache()
    yield
    clear_cache()


def test_collect_facts_normalizes_repository_metadata():
    facts = collect_facts("octo", "demo", FakeClient(), now=NOW)

    repo = facts["repo"]
    assert repo["full_name"] == "octo/demo"
    assert repo["description"] == "A demo project"
    assert repo["archived"] is False
    assert repo["stargazers_count"] == 120
    assert repo["language"] == "Python"
    assert repo["default_branch"] == "trunk"
    assert repo["license"] == "MIT"
    assert repo["topics"] == ["cli", "tool"]
    assert repo["pushed_at"] == "2026-12-20T10:00:00Z"
    assert facts["fetched_at"] == "2026-12-28T12:00:00Z"


def test_collect_facts_normalizes_readme_tree_issues_and_commits():
    facts = collect_facts("octo", "demo", FakeClient(), now=NOW)

    assert facts["readme"] == {
        "exists": True,
        "length": len("# Readme"),
        "text": "# Readme",
    }
    # Only files (blobs), not folders, and folders don't appear.
    assert facts["tree"] == {
        "available": True,
        "truncated": False,
        "paths": ["README.md", "src/app.py", "tests/test_app.py"],
    }
    # Pull requests are filtered out of the issues list.
    assert len(facts["issues"]) == 1
    assert facts["issues"][0] == {
        "number": 12,
        "title": "Add docs",
        "html_url": "https://github.com/octo/demo/issues/12",
        "labels": ["good first issue", "docs"],
        "created_at": "2026-11-01T00:00:00Z",
        "updated_at": "2026-12-20T00:00:00Z",
        "comments": 3,
    }
    assert facts["commits"] == {
        "recent_count": 3,
        "window_days": RECENT_WINDOW_DAYS,
        "capped": False,
    }


def test_collect_facts_uses_default_branch_and_90_day_cutoff():
    client = FakeClient()
    collect_facts("octo", "demo", client, now=NOW)

    assert [call[0] for call in client.calls] == [
        "repo",
        "readme",
        "tree",
        "issues",
        "commits",
    ]
    assert client.calls[2] == ("tree", "octo", "demo", "trunk")
    assert client.calls[4][3] == NOW - timedelta(days=RECENT_WINDOW_DAYS)


def test_empty_repository_is_handled_gracefully():
    client = FakeClient(
        repo_data={
            "full_name": "octo/empty",
            "html_url": "https://github.com/octo/empty",
            "description": None,
            "archived": False,
            "default_branch": "main",
            "size": 0,
            "pushed_at": None,
            "license": None,
        },
        readme=None,
        tree=None,
        issues=[],
        commits=[],
    )

    facts = collect_facts("octo", "empty", client, now=NOW)

    assert facts["repo"]["description"] == ""
    assert facts["repo"]["license"] is None
    assert facts["repo"]["stargazers_count"] == 0
    assert facts["readme"] == {"exists": False, "length": 0, "text": ""}
    assert facts["tree"] == {"available": False, "truncated": False, "paths": []}
    assert facts["issues"] == []
    assert facts["commits"]["recent_count"] == 0


def test_truncated_tree_is_flagged():
    tree = {"truncated": True, "tree": [{"path": "a.txt", "type": "blob"}]}
    facts = collect_facts("octo", "demo", FakeClient(tree=tree), now=NOW)
    assert facts["tree"]["truncated"] is True


def test_second_call_uses_cache_even_with_different_case():
    client = FakeClient()

    first = collect_facts("octo", "demo", client, now=NOW)
    second = collect_facts("OCTO", "Demo", client, now=NOW)

    assert len(client.calls) == 5  # only the first call hit the API
    assert first == second


def test_cache_can_be_bypassed():
    client = FakeClient()

    collect_facts("octo", "demo", client, now=NOW, use_cache=False)
    collect_facts("octo", "demo", client, now=NOW, use_cache=False)

    assert len(client.calls) == 10


def test_bypassing_cache_refreshes_the_cached_snapshot():
    client = FakeClient()
    later = NOW + timedelta(minutes=10)

    first = collect_facts("octo", "demo", client, now=NOW)
    fresh = collect_facts("octo", "demo", client, now=later, use_cache=False)
    after = collect_facts("octo", "demo", client, now=NOW)

    assert len(client.calls) == 10  # the third call was served from cache
    assert fresh["fetched_at"] != first["fetched_at"]
    assert after["fetched_at"] == fresh["fetched_at"]


def test_cache_expires_after_ttl(monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(collector.time, "monotonic", lambda: clock["now"])
    client = FakeClient()

    collect_facts("octo", "demo", client, now=NOW)
    clock["now"] += CACHE_TTL_SECONDS + 1
    collect_facts("octo", "demo", client, now=NOW)

    assert len(client.calls) == 10


def test_caller_cannot_corrupt_cached_facts():
    client = FakeClient()

    first = collect_facts("octo", "demo", client, now=NOW)
    first["repo"]["full_name"] = "changed/by-caller"

    second = collect_facts("octo", "demo", client, now=NOW)
    assert second["repo"]["full_name"] == "octo/demo"
