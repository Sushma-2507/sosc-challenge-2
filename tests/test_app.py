"""Tests for the Flask route and the /api/analyze endpoint.

The collector is replaced with a fake, so these tests never touch GitHub.
"""

import pytest

import app as app_module
from app import app
from healthcheck.github_client import (
    GitHubError,
    GitHubUnavailableError,
    RateLimitError,
    RepoNotFoundError,
)


@pytest.fixture
def client():
    app.config.update(TESTING=True)
    with app.test_client() as test_client:
        yield test_client


@pytest.fixture
def collector_calls(monkeypatch, facts):
    """Replace collect_facts with a fake that returns the sample facts."""
    calls = []

    def fake_collect_facts(owner, repo, client=None, *, use_cache=True, now=None):
        calls.append({"owner": owner, "repo": repo, "use_cache": use_cache})
        return facts

    monkeypatch.setattr(app_module, "collect_facts", fake_collect_facts)
    return calls


@pytest.fixture
def failing_collector(monkeypatch):
    """Make collect_facts raise the given exception."""

    def _install(error):
        def fake_collect_facts(*args, **kwargs):
            raise error

        monkeypatch.setattr(app_module, "collect_facts", fake_collect_facts)

    return _install


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


def test_home_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Repo Health Checker" in response.data


def test_home_page_contains_dashboard_hooks(client):
    html = client.get("/").get_data(as_text=True)
    for marker in (
        'id="search-form"',
        'id="repo-input"',
        'id="results"',
        'id="intro"',
        'id="score-ring"',
        'id="steps-list"',
        "/static/app.js",
        "/static/style.css",
        "/static/favicon.svg",
    ):
        assert marker in html, marker


def test_home_page_prefills_repo_query_safely(client):
    html = client.get("/?repo=<script>alert(1)</script>").get_data(as_text=True)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html


# ---------------------------------------------------------------------------
# Successful analysis
# ---------------------------------------------------------------------------


def test_analyze_returns_full_report(client, collector_calls):
    response = client.get("/api/analyze?repo=https://github.com/octo/demo")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    report = response.get_json()
    assert set(report) == {
        "repo",
        "fetched_at",
        "overall",
        "verdict",
        "categories",
        "checks",
        "first_steps",
    }
    assert report["repo"]["full_name"] == "octo/demo"
    assert report["overall"] == 100
    assert report["verdict"]["label"] == "Great place to start"
    assert len(report["checks"]) == 16
    assert collector_calls == [{"owner": "octo", "repo": "demo", "use_cache": True}]


@pytest.mark.parametrize(
    ("raw", "owner", "repo"),
    [
        ("octo/demo", "octo", "demo"),
        ("https://github.com/octo/demo.git", "octo", "demo"),
        ("https://github.com/octo/demo/issues", "octo", "demo"),
        ("  octo/demo  ", "octo", "demo"),
    ],
)
def test_analyze_accepts_forgiving_repo_formats(
    client, collector_calls, raw, owner, repo
):
    response = client.get("/api/analyze", query_string={"repo": raw})
    assert response.status_code == 200
    assert collector_calls == [{"owner": owner, "repo": repo, "use_cache": True}]


@pytest.mark.parametrize("flag", ["1", "true", "yes", "TRUE"])
def test_refresh_bypasses_cache(client, collector_calls, flag):
    response = client.get(
        "/api/analyze", query_string={"repo": "octo/demo", "refresh": flag}
    )
    assert response.status_code == 200
    assert collector_calls[0]["use_cache"] is False


def test_refresh_absent_or_zero_uses_cache(client, collector_calls):
    client.get("/api/analyze", query_string={"repo": "octo/demo"})
    client.get("/api/analyze", query_string={"repo": "octo/demo", "refresh": "0"})
    assert [call["use_cache"] for call in collector_calls] == [True, True]


# ---------------------------------------------------------------------------
# Friendly errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "query",
    [
        {},
        {"repo": ""},
        {"repo": "   "},
        {"repo": "https://github.com/onlyowner"},
        {"repo": "https://gitlab.com/octo/demo"},
        {"repo": "not a repo!"},
    ],
)
def test_bad_input_returns_400_without_calling_github(client, collector_calls, query):
    response = client.get("/api/analyze", query_string=query)

    assert response.status_code == 400
    body = response.get_json()
    assert set(body) == {"error"}
    assert body["error"]
    assert collector_calls == []


def test_repo_not_found_returns_404(client, failing_collector):
    failing_collector(RepoNotFoundError("Repository not found. Check the link."))
    response = client.get("/api/analyze?repo=octo/missing")

    assert response.status_code == 404
    assert response.get_json() == {"error": "Repository not found. Check the link."}


def test_rate_limit_returns_429(client, failing_collector):
    failing_collector(RateLimitError())
    response = client.get("/api/analyze?repo=octo/demo")

    assert response.status_code == 429
    assert "request limit" in response.get_json()["error"].lower()


def test_github_down_returns_502(client, failing_collector):
    failing_collector(GitHubUnavailableError("Couldn't reach GitHub."))
    response = client.get("/api/analyze?repo=octo/demo")

    assert response.status_code == 502
    assert response.get_json() == {"error": "Couldn't reach GitHub."}


def test_other_github_errors_return_502(client, failing_collector):
    failing_collector(GitHubError("GitHub refused the request (HTTP 403)."))
    response = client.get("/api/analyze?repo=octo/demo")

    assert response.status_code == 502
    assert "refused" in response.get_json()["error"]


def test_unexpected_error_returns_generic_500(client, failing_collector, monkeypatch):
    logged = []
    monkeypatch.setattr(
        app_module.app.logger, "exception", lambda *a, **k: logged.append(a)
    )
    failing_collector(RuntimeError("secret internal detail"))
    response = client.get("/api/analyze?repo=octo/demo")

    assert response.status_code == 500
    body = response.get_json()
    assert set(body) == {"error"}
    assert "secret internal detail" not in body["error"]
    assert logged  # the real error was logged on the server
