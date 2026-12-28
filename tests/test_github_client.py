"""Tests for GitHub URL parsing and the GitHub API client.

All HTTP calls are faked, so these tests run offline and never use the real
GitHub rate limit.
"""

from datetime import datetime, timezone

import pytest
import requests

from healthcheck.github_client import (
    GitHubClient,
    GitHubError,
    GitHubUnavailableError,
    InvalidRepoError,
    RateLimitError,
    RepoNotFoundError,
    parse_repo_input,
)


@pytest.fixture(autouse=True)
def clear_github_token(monkeypatch):
    """A real token in the environment must never affect the tests."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)


# ---------------------------------------------------------------------------
# URL parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://github.com/pallets/flask", ("pallets", "flask")),
        ("http://github.com/pallets/flask/", ("pallets", "flask")),
        ("https://www.github.com/pallets/flask.git", ("pallets", "flask")),
        ("github.com/pallets/flask", ("pallets", "flask")),
        ("pallets/flask", ("pallets", "flask")),
        ("  https://github.com/pallets/flask  ", ("pallets", "flask")),
        ("https://github.com/pallets/flask/issues", ("pallets", "flask")),
        ("https://github.com/pallets/flask/tree/main/src", ("pallets", "flask")),
        ("https://github.com/vercel/next.js?tab=readme-ov-file", ("vercel", "next.js")),
        ("git@github.com:pallets/flask.git", ("pallets", "flask")),
        ("pallets/flask.git", ("pallets", "flask")),
    ],
)
def test_parse_repo_input_accepts_common_formats(raw, expected):
    assert parse_repo_input(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "https://github.com/onlyowner",
        "https://github.com/owner/",
        "https://gitlab.com/owner/repo",
        "ftp://github.com/owner/repo",
        "https://github.com/owner/repo with space",
        "https://github.com/bad_owner/repo",
        "owner/.git",
        "owner/..",
    ],
)
def test_parse_repo_input_rejects_invalid(raw):
    with pytest.raises(InvalidRepoError):
        parse_repo_input(raw)


# ---------------------------------------------------------------------------
# Fakes for the HTTP layer
# ---------------------------------------------------------------------------


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None, text=""):
        self.status_code = status_code
        self._payload = {} if payload is None else payload
        self.headers = headers or {}
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeSession:
    def __init__(self, response=None, error=None):
        self.headers = {}
        self.response = response
        self.error = error
        self.calls = []

    def get(self, url, params=None, timeout=None, headers=None):
        self.calls.append(
            {"url": url, "params": params, "timeout": timeout, "headers": headers}
        )
        if self.error is not None:
            raise self.error
        return self.response


def make_client(response=None, error=None, token=None):
    session = FakeSession(response=response, error=error)
    client = GitHubClient(token=token, session=session)
    return client, session


# ---------------------------------------------------------------------------
# Successful requests
# ---------------------------------------------------------------------------


def test_get_repo_returns_repository_data():
    payload = {"full_name": "pallets/flask", "stargazers_count": 70000}
    client, session = make_client(FakeResponse(200, payload))

    assert client.get_repo("pallets", "flask") == payload

    call = session.calls[0]
    assert call["url"] == "https://api.github.com/repos/pallets/flask"
    assert call["timeout"] == 10
    assert session.headers["Accept"] == "application/vnd.github+json"
    assert "User-Agent" in session.headers
    assert "Authorization" not in session.headers


def test_token_argument_adds_authorization_header():
    _, session = make_client(FakeResponse(200, {}), token="test-token")
    assert session.headers["Authorization"] == "Bearer test-token"


def test_token_can_come_from_environment(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "env-token")
    session = FakeSession(response=FakeResponse(200, {}))
    GitHubClient(session=session)
    assert session.headers["Authorization"] == "Bearer env-token"


# ---------------------------------------------------------------------------
# Friendly errors
# ---------------------------------------------------------------------------


def test_404_becomes_repo_not_found():
    client, _ = make_client(FakeResponse(404, {"message": "Not Found"}))
    with pytest.raises(RepoNotFoundError, match="not found"):
        client.get_repo("ghost", "missing")


def test_403_rate_limit_reports_reset_time():
    reset_epoch = 1_800_000_000
    response = FakeResponse(
        403,
        {"message": "API rate limit exceeded"},
        headers={
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": str(reset_epoch),
        },
    )
    client, _ = make_client(response)

    with pytest.raises(RateLimitError) as excinfo:
        client.get_repo("pallets", "flask")

    assert excinfo.value.reset_at == datetime.fromtimestamp(reset_epoch, tz=timezone.utc)
    assert "request limit" in str(excinfo.value).lower()


def test_429_uses_retry_after_header():
    response = FakeResponse(
        429,
        {"message": "Too Many Requests"},
        headers={"Retry-After": "60"},
    )
    client, _ = make_client(response)

    with pytest.raises(RateLimitError) as excinfo:
        client.get_repo("pallets", "flask")

    assert excinfo.value.reset_at is not None


def test_403_without_rate_limit_is_not_called_rate_limit():
    client, _ = make_client(FakeResponse(403, {"message": "Forbidden"}))
    with pytest.raises(GitHubError) as excinfo:
        client.get_repo("pallets", "flask")
    assert not isinstance(excinfo.value, RateLimitError)
    assert "403" in str(excinfo.value)


def test_server_error_becomes_unavailable():
    client, _ = make_client(FakeResponse(503, {"message": "Service Unavailable"}))
    with pytest.raises(GitHubUnavailableError):
        client.get_repo("pallets", "flask")


def test_connection_problem_becomes_unavailable():
    client, _ = make_client(error=requests.ConnectionError("boom"))
    with pytest.raises(GitHubUnavailableError, match="Couldn't reach GitHub"):
        client.get_repo("pallets", "flask")


def test_invalid_json_becomes_friendly_error():
    client, _ = make_client(FakeResponse(200, ValueError("not json")))
    with pytest.raises(GitHubError, match="unexpected response"):
        client.get_repo("pallets", "flask")


# ---------------------------------------------------------------------------
# README, tree, issues and commits endpoints
# ---------------------------------------------------------------------------


def test_get_readme_requests_raw_markdown():
    client, session = make_client(FakeResponse(200, text="# Flask\nHello"))

    assert client.get_readme("pallets", "flask") == "# Flask\nHello"

    call = session.calls[0]
    assert call["url"] == "https://api.github.com/repos/pallets/flask/readme"
    assert call["headers"]["Accept"] == "application/vnd.github.raw+json"


def test_get_readme_missing_returns_none():
    client, _ = make_client(FakeResponse(404, {"message": "Not Found"}))
    assert client.get_readme("pallets", "flask") is None


def test_get_tree_requests_recursive_tree():
    tree = {
        "sha": "abc",
        "truncated": False,
        "tree": [{"path": "README.md", "type": "blob"}],
    }
    client, session = make_client(FakeResponse(200, tree))

    assert client.get_tree("pallets", "flask", "main") == tree

    call = session.calls[0]
    assert call["url"] == "https://api.github.com/repos/pallets/flask/git/trees/main"
    assert call["params"] == {"recursive": "1"}


def test_get_tree_on_empty_repo_returns_none():
    client, _ = make_client(
        FakeResponse(409, {"message": "Git Repository is empty."})
    )
    assert client.get_tree("pallets", "flask", "main") is None


def test_get_open_issues_requests_latest_open_issues():
    issues = [{"number": 1, "title": "Bug"}]
    client, session = make_client(FakeResponse(200, issues))

    assert client.get_open_issues("pallets", "flask") == issues

    call = session.calls[0]
    assert call["url"] == "https://api.github.com/repos/pallets/flask/issues"
    assert call["params"]["state"] == "open"
    assert call["params"]["sort"] == "updated"
    assert call["params"]["per_page"] == 100


def test_get_open_issues_unexpected_payload_is_friendly_error():
    client, _ = make_client(FakeResponse(200, {"message": "oops"}))
    with pytest.raises(GitHubError, match="unexpected response"):
        client.get_open_issues("pallets", "flask")


def test_get_recent_commits_sends_since_and_page_size():
    since = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    commits = [{"sha": "abc"}]
    client, session = make_client(FakeResponse(200, commits))

    assert client.get_recent_commits("pallets", "flask", since) == commits

    call = session.calls[0]
    assert call["url"] == "https://api.github.com/repos/pallets/flask/commits"
    assert call["params"]["since"] == "2026-01-01T12:00:00Z"
    assert call["params"]["per_page"] == 100


def test_get_recent_commits_on_empty_repo_returns_empty_list():
    since = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    client, _ = make_client(
        FakeResponse(409, {"message": "Git Repository is empty."})
    )
    assert client.get_recent_commits("pallets", "flask", since) == []
