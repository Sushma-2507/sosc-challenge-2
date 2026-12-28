"""Shared pytest fixtures: sample facts for a healthy beginner-friendly repo."""

import pytest

BASE_README = (
    "# Demo Project\n\n"
    + "A friendly demo project for testing. " * 12
    + "\n\n## Installation\n\nRun `pip install -r requirements.txt`.\n\n"
    "## Usage\n\nRun `python app.py`.\n"
)


def base_facts():
    return {
        "fetched_at": "2026-12-28T12:00:00Z",
        "repo": {
            "owner": "octo",
            "name": "demo",
            "full_name": "octo/demo",
            "html_url": "https://github.com/octo/demo",
            "description": "A friendly demo project",
            "archived": False,
            "stargazers_count": 120,
            "forks_count": 10,
            "open_issues_count": 12,
            "language": "Python",
            "default_branch": "main",
            "pushed_at": "2026-12-20T10:00:00Z",
            "created_at": "2024-01-01T00:00:00Z",
            "size_kb": 250,
            "license": "MIT",
            "topics": [],
            "is_fork": False,
        },
        "readme": {
            "exists": True,
            "length": len(BASE_README.strip()),
            "text": BASE_README,
        },
        "tree": {
            "available": True,
            "truncated": False,
            "paths": [
                "README.md",
                "CONTRIBUTING.md",
                "CODE_OF_CONDUCT.md",
                "LICENSE",
                "requirements.txt",
                ".github/ISSUE_TEMPLATE/bug_report.md",
                ".github/pull_request_template.md",
                "src/app.py",
                "tests/test_app.py",
            ],
        },
        "issues": [
            {
                "number": 10,
                "title": "Fix typo in docs",
                "html_url": "https://github.com/octo/demo/issues/10",
                "labels": ["good first issue", "documentation"],
                "created_at": "2026-12-01T00:00:00Z",
                "updated_at": "2026-12-15T00:00:00Z",
                "comments": 2,
            },
            {
                "number": 11,
                "title": "Add Windows setup notes",
                "html_url": "https://github.com/octo/demo/issues/11",
                "labels": ["help wanted"],
                "created_at": "2026-12-02T00:00:00Z",
                "updated_at": "2026-12-10T00:00:00Z",
                "comments": 1,
            },
            {
                "number": 12,
                "title": "Crash when file is missing",
                "html_url": "https://github.com/octo/demo/issues/12",
                "labels": ["bug"],
                "created_at": "2026-12-03T00:00:00Z",
                "updated_at": "2026-12-01T00:00:00Z",
                "comments": 0,
            },
        ],
        "commits": {"recent_count": 25, "window_days": 90, "capped": False},
    }


@pytest.fixture
def facts():
    """Facts for a friendly, healthy sample repository."""
    return base_facts()


@pytest.fixture
def make_facts():
    """Return a factory that builds sample facts with overrides.

    Top-level keys replace the value; dict values are merged one level deep so
    a test can write ``make_facts(repo={"archived": True})``.
    """

    def _make(**overrides):
        data = base_facts()
        for key, value in overrides.items():
            if isinstance(value, dict) and isinstance(data.get(key), dict):
                data[key] = {**data[key], **value}
            else:
                data[key] = value
        return data

    return _make
