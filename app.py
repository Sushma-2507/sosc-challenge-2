"""Repo Health Checker - Flask application entry point."""

from __future__ import annotations

from flask import Flask, Response, jsonify, render_template, request

from healthcheck.collector import collect_facts
from healthcheck.github_client import (
    GitHubError,
    GitHubUnavailableError,
    InvalidRepoError,
    RateLimitError,
    RepoNotFoundError,
    parse_repo_input,
)
from healthcheck.scoring import build_report

app = Flask(__name__)

# Friendly error type -> HTTP status code.
_STATUS_BY_ERROR = (
    (InvalidRepoError, 400),
    (RepoNotFoundError, 404),
    (RateLimitError, 429),
    (GitHubUnavailableError, 502),
)


def _error(message: str, status: int) -> tuple[Response, int]:
    return jsonify({"error": message}), status


def _status_for(error: GitHubError) -> int:
    for error_type, status in _STATUS_BY_ERROR:
        if isinstance(error, error_type):
            return status
    return 502


@app.after_request
def add_api_cache_headers(response: Response) -> Response:
    """API answers should always be fresh (the collector has its own cache)."""
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/")
def home() -> str:
    """Show the dashboard page."""
    return render_template("index.html")


@app.route("/api/analyze")
def analyze() -> Response | tuple[Response, int]:
    """Analyze a public GitHub repository and return a JSON health report.

    Query parameters:
      repo     GitHub link or "owner/repo" text (required)
      refresh  set to 1/true to skip the in-memory cache (optional)
    """
    raw_repo = request.args.get("repo", "")
    refresh = request.args.get("refresh", "").strip().lower() in {"1", "true", "yes"}

    try:
        owner, repo = parse_repo_input(raw_repo)
        facts = collect_facts(owner, repo, use_cache=not refresh)
        report = build_report(facts)
    except GitHubError as exc:
        return _error(str(exc), _status_for(exc))
    except Exception:  # noqa: BLE001 - last line of defence for the API
        app.logger.exception("Unexpected error while analyzing a repository")
        return _error(
            "Something went wrong on our side. Please try again in a moment.",
            500,
        )

    return jsonify(report)


if __name__ == "__main__":
    # Debug mode is off by default. While developing locally, run
    # `flask --app app run --debug` instead to get auto-reload.
    app.run()
