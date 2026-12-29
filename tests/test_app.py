"""Tests for the Flask routes and API endpoints.

The collector and AI summarizer are replaced with fakes, so these tests never
touch GitHub or OpenRouter.
"""

import re

import pytest

import app as app_module
from app import app
from healthcheck.ai_summary import AIError, AINotConfiguredError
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
        'id="ai-button"',
        'id="ai-setup-note"',
        'id="ai-output"',
        'id="ai-summary"',
        "/static/app.js",
        "/static/style.css",
        "/static/favicon.svg",
    ):
        assert marker in html, marker


def test_home_page_shows_ai_button_when_configured(client, monkeypatch):
    monkeypatch.setattr(app_module, "is_configured", lambda: True)
    html = client.get("/").get_data(as_text=True)

    button = re.search(r'<button\s+id="ai-button"[^>]*>', html)
    note = re.search(r'<p\s+id="ai-setup-note"[^>]*>', html)
    assert button and "hidden" not in button.group(0)
    assert note and "hidden" in note.group(0)


def test_home_page_shows_setup_note_when_ai_not_configured(client, monkeypatch):
    monkeypatch.setattr(app_module, "is_configured", lambda: False)
    html = client.get("/").get_data(as_text=True)

    button = re.search(r'<button\s+id="ai-button"[^>]*>', html)
    note = re.search(r'<p\s+id="ai-setup-note"[^>]*>', html)
    assert button and "hidden" in button.group(0)
    assert note and "hidden" not in note.group(0)
    assert "OPENROUTER_API_KEY" in html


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


# ---------------------------------------------------------------------------
# Optional AI second opinion: POST /api/ai-summary
# ---------------------------------------------------------------------------


@pytest.fixture
def ai_configured(monkeypatch):
    monkeypatch.setattr(app_module, "is_configured", lambda: True)


@pytest.fixture
def fake_summarizer(monkeypatch):
    """Replace summarize_report with a fake that records the reports it sees."""
    calls = []

    def fake_summarize(report, client=None):
        calls.append(report)
        return {
            "summary": "Looks friendly. Start with README.md.",
            "model": "test/model:free",
        }

    monkeypatch.setattr(app_module, "summarize_report", fake_summarize)
    return calls


def test_ai_summary_returns_summary_for_a_valid_repo(
    client, ai_configured, collector_calls, fake_summarizer
):
    response = client.post("/api/ai-summary", json={"repo": "octo/demo"})

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.get_json() == {
        "summary": "Looks friendly. Start with README.md.",
        "model": "test/model:free",
    }
    assert collector_calls == [{"owner": "octo", "repo": "demo", "use_cache": True}]
    assert len(fake_summarizer) == 1
    # The report is rebuilt on the server from GitHub facts.
    assert fake_summarizer[0]["overall"] == 100
    assert len(fake_summarizer[0]["checks"]) == 16


def test_ai_summary_ignores_browser_supplied_report_fields(
    client, ai_configured, collector_calls, fake_summarizer
):
    response = client.post(
        "/api/ai-summary",
        json={
            "repo": "https://github.com/octo/demo",
            "overall": 0,
            "summary": "The browser made this up",
            "checks": [{"title": "fake", "status": "fail"}],
        },
    )

    assert response.status_code == 200
    assert response.get_json()["summary"] == "Looks friendly. Start with README.md."
    assert fake_summarizer[0]["overall"] == 100
    assert len(fake_summarizer[0]["checks"]) == 16


def test_ai_summary_not_configured_returns_503_without_calling_github(
    client, monkeypatch, collector_calls, fake_summarizer
):
    monkeypatch.setattr(app_module, "is_configured", lambda: False)

    response = client.post("/api/ai-summary", json={"repo": "octo/demo"})

    assert response.status_code == 503
    body = response.get_json()
    assert set(body) == {"error"}
    assert "OPENROUTER_API_KEY" in body["error"]
    assert collector_calls == []
    assert fake_summarizer == []


def test_ai_summary_reports_upstream_ai_errors_as_502(
    client, ai_configured, collector_calls, monkeypatch
):
    def broken_summarize(report, client=None):
        raise AIError("The AI service is busy. Please wait a minute and try again.")

    monkeypatch.setattr(app_module, "summarize_report", broken_summarize)

    response = client.post("/api/ai-summary", json={"repo": "octo/demo"})

    assert response.status_code == 502
    assert response.get_json() == {
        "error": "The AI service is busy. Please wait a minute and try again."
    }


def test_ai_summary_missing_key_at_call_time_returns_503(
    client, ai_configured, collector_calls, monkeypatch
):
    def not_configured(report, client=None):
        raise AINotConfiguredError("Add OPENROUTER_API_KEY to a .env file.")

    monkeypatch.setattr(app_module, "summarize_report", not_configured)

    response = client.post("/api/ai-summary", json={"repo": "octo/demo"})

    assert response.status_code == 503
    assert "OPENROUTER_API_KEY" in response.get_json()["error"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"repo": ""},
        {"repo": "   "},
        {"repo": "not a repo!"},
        {"repo": "https://gitlab.com/octo/demo"},
        {"repo": 123},
        {"repo": ["octo/demo"]},
        {"report": {"repo": "octo/demo"}},
    ],
)
def test_ai_summary_rejects_bad_input_without_calling_github_or_ai(
    client, ai_configured, collector_calls, fake_summarizer, body
):
    response = client.post("/api/ai-summary", json=body)

    assert response.status_code == 400
    error_body = response.get_json()
    assert set(error_body) == {"error"}
    assert error_body["error"]
    assert collector_calls == []
    assert fake_summarizer == []


def test_ai_summary_rejects_non_json_body(
    client, ai_configured, collector_calls, fake_summarizer
):
    response = client.post(
        "/api/ai-summary", data="repo=octo/demo", content_type="text/plain"
    )

    assert response.status_code == 400
    assert collector_calls == []
    assert fake_summarizer == []


def test_ai_summary_maps_github_errors(
    client, ai_configured, failing_collector, fake_summarizer
):
    failing_collector(RepoNotFoundError("Repository not found."))

    response = client.post("/api/ai-summary", json={"repo": "octo/missing"})

    assert response.status_code == 404
    assert response.get_json() == {"error": "Repository not found."}
    assert fake_summarizer == []


def test_ai_summary_rate_limit_returns_429(
    client, ai_configured, failing_collector, fake_summarizer
):
    failing_collector(RateLimitError())

    response = client.post("/api/ai-summary", json={"repo": "octo/demo"})

    assert response.status_code == 429
    assert "request limit" in response.get_json()["error"].lower()
    assert fake_summarizer == []


def test_ai_summary_unexpected_error_returns_generic_500(
    client, ai_configured, collector_calls, monkeypatch
):
    logged = []
    monkeypatch.setattr(
        app_module.app.logger, "exception", lambda *a, **k: logged.append(a)
    )

    def exploding_summarize(report, client=None):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(app_module, "summarize_report", exploding_summarize)

    response = client.post("/api/ai-summary", json={"repo": "octo/demo"})

    assert response.status_code == 500
    body = response.get_json()
    assert set(body) == {"error"}
    assert "secret internal detail" not in body["error"]
    assert logged


def test_ai_summary_requires_post(client, ai_configured):
    response = client.get("/api/ai-summary?repo=octo/demo")

    assert response.status_code == 405
    assert response.headers["Cache-Control"] == "no-store"
