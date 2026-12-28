"""Turn check results into scores, a verdict and a beginner action plan."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from healthcheck.checks import (
    CATEGORIES,
    find_contributing_file,
    find_good_first_issues,
    find_help_wanted_issues,
    find_manifest_file,
    find_readme_file,
    run_checks,
)

# A pass earns full weight, a warning earns half, a failure earns nothing.
STATUS_CREDIT = {"pass": 1.0, "warn": 0.5, "fail": 0.0}


def score_checks(check_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Return per-category scores and the weighted overall score (0-100)."""
    categories = []
    for category in CATEGORIES:
        items = [c for c in check_results if c.get("category") == category["id"]]
        total_weight = sum(c.get("weight", 0) for c in items)
        earned = sum(
            c.get("weight", 0) * STATUS_CREDIT.get(c.get("status"), 0.0)
            for c in items
        )
        categories.append(
            {
                "id": category["id"],
                "label": category["label"],
                "weight": category["weight"],
                "score": round(100 * earned / total_weight) if total_weight else 0,
                "passed": sum(1 for c in items if c.get("status") == "pass"),
                "total": len(items),
            }
        )

    total_category_weight = sum(c["weight"] for c in CATEGORIES)
    overall = round(
        sum(cat["score"] * cat["weight"] for cat in categories)
        / total_category_weight
    )
    return {"overall": overall, "categories": categories}


def verdict_for(
    overall: int, archived: bool = False, has_starter_issues: bool = True
) -> dict[str, str]:
    """Return a short verdict label, tone and summary for the overall score."""
    if archived:
        return {
            "label": "Archived - read-only",
            "tone": "bad",
            "summary": (
                "This repository is archived, so you cannot contribute to it. "
                "You can still read the code to learn, but pick another project for your first contribution."
            ),
        }
    if overall >= 80 and has_starter_issues:
        return {
            "label": "Great place to start",
            "tone": "good",
            "summary": (
                "This repository looks beginner-friendly. Pick one of the starter issues "
                "and say hello to the maintainers."
            ),
        }
    if overall >= 80:
        # A healthy project without beginner-labeled issues is still a decent
        # place to contribute, but calling it "great for a first contribution"
        # would be misleading.
        return {
            "label": "Good, but check the gaps",
            "tone": "ok",
            "summary": (
                "This looks like a solid project, but no open issues are labeled for beginners. "
                "Read the gaps below and ask the maintainers where you can help."
            ),
        }
    if overall >= 60:
        return {
            "label": "Good, but check the gaps",
            "tone": "ok",
            "summary": (
                "This can be a good first project, but read the gaps below "
                "before you spend time on it."
            ),
        }
    if overall >= 40:
        return {
            "label": "A bit risky for a first contribution",
            "tone": "warn",
            "summary": (
                "Some things a beginner needs are missing. Try it only if you feel "
                "adventurous or have someone to help you."
            ),
        }
    return {
        "label": "Not beginner-friendly right now",
        "tone": "bad",
        "summary": (
            "This repository is missing too many beginner basics. "
            "It will probably be easier to start somewhere else."
        ),
    }


def _tree_paths(facts: dict[str, Any]) -> list[str]:
    tree = facts.get("tree") or {}
    paths = tree.get("paths")
    return list(paths) if isinstance(paths, list) else []


def _blob_url(html_url: str, branch: str, path: str) -> str:
    """Build a GitHub link to a file on the repository's default branch."""
    base = html_url.rstrip("/")
    return f"{base}/blob/{quote(branch, safe='')}/{quote(path, safe='/')}"


def _issue_links(issues: list[dict[str, Any]]) -> list[dict[str, str]]:
    links = []
    for issue in issues[:5]:
        url = str(issue.get("html_url") or "")
        if not url:
            continue
        number = issue.get("number")
        prefix = f"#{number} " if number is not None else ""
        title = str(issue.get("title") or "Untitled issue")
        links.append({"label": f"{prefix}{title}", "url": url})
    return links


def build_first_steps(facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Build a short, link-rich action plan for a beginner."""
    repo = facts.get("repo") or {}
    html_url = str(repo.get("html_url") or "").rstrip("/")
    branch = str(repo.get("default_branch") or "main")
    paths = _tree_paths(facts)

    if repo.get("archived"):
        return [
            {
                "title": "This repository is archived",
                "detail": (
                    "Archived repositories are read-only: you cannot open issues or pull requests. "
                    "You can still read the code to learn, but pick a different repository "
                    "for your first contribution."
                ),
                "links": [],
            }
        ]

    def file_link(label: str, path: str) -> dict[str, str]:
        return {"label": label, "url": _blob_url(html_url, branch, path)}

    steps: list[dict[str, Any]] = []

    # Step 1: understand the project
    readme_path = find_readme_file(paths)
    if readme_path and html_url:
        steps.append(
            {
                "title": "1. Understand the project",
                "detail": "Read the README to learn what the project does and whether it interests you.",
                "links": [file_link(f"Open {readme_path}", readme_path)],
            }
        )
    elif (facts.get("readme") or {}).get("exists"):
        steps.append(
            {
                "title": "1. Understand the project",
                "detail": "Read the README on the repository page. It explains what the project does.",
                "links": (
                    [{"label": "Open the repository", "url": html_url}] if html_url else []
                ),
            }
        )
    else:
        steps.append(
            {
                "title": "1. Understand the project",
                "detail": (
                    "No README was found. Check the repository description or ask the maintainers "
                    "what the project does."
                ),
                "links": (
                    [{"label": "Open the repository", "url": html_url}] if html_url else []
                ),
            }
        )

    # Step 2: read the contribution guide
    contributing_path = find_contributing_file(paths)
    if contributing_path and html_url:
        steps.append(
            {
                "title": "2. Read how to contribute",
                "detail": "The CONTRIBUTING guide explains the project's rules for issues and pull requests.",
                "links": [file_link(f"Open {contributing_path}", contributing_path)],
            }
        )
    else:
        steps.append(
            {
                "title": "2. Read how to contribute",
                "detail": (
                    "No CONTRIBUTING file was found. Look for contribution notes in the README, "
                    "or ask the maintainers how they prefer to receive changes."
                ),
                "links": [],
            }
        )

    # Step 3: set the project up locally
    manifest_path = find_manifest_file(paths)
    if manifest_path and html_url:
        steps.append(
            {
                "title": "3. Set up the project on your computer",
                "detail": (
                    f"Dependencies are listed in {manifest_path}. Follow the README's setup steps, "
                    "then try running the tests."
                ),
                "links": [file_link(f"Open {manifest_path}", manifest_path)],
            }
        )
    else:
        steps.append(
            {
                "title": "3. Set up the project on your computer",
                "detail": (
                    "No dependency file was spotted. Check the README for setup steps, "
                    "or ask maintainers how they run the project."
                ),
                "links": [],
            }
        )

    # Step 4: pick a first task
    issues = facts.get("issues") or []
    good_issues = find_good_first_issues(issues)
    if good_issues:
        count = len(good_issues)
        word = "issue" if count == 1 else "issues"
        steps.append(
            {
                "title": "4. Pick a starter issue",
                "detail": (
                    f"Found {count} open {word} labeled for beginners. Open one, read it fully, "
                    "and comment to say you would like to work on it."
                ),
                "links": _issue_links(good_issues),
            }
        )
    else:
        help_wanted = find_help_wanted_issues(issues)
        if help_wanted:
            steps.append(
                {
                    "title": "4. Pick a starter issue",
                    "detail": (
                        "No 'good first issue' labels were found, but there are 'help wanted' issues. "
                        "Read one and ask the maintainers whether it is suitable for a beginner."
                    ),
                    "links": _issue_links(help_wanted),
                }
            )
        else:
            steps.append(
                {
                    "title": "4. Pick a starter issue",
                    "detail": (
                        "No starter issues were found. Open a friendly issue or discussion "
                        "asking where a beginner can help."
                    ),
                    "links": [],
                }
            )

    return steps


def build_report(facts: dict[str, Any]) -> dict[str, Any]:
    """Run checks, score them and assemble everything the web page needs."""
    check_results = run_checks(facts)
    scoring = score_checks(check_results)
    repo = facts.get("repo") or {}
    archived = bool(repo.get("archived"))
    issues = facts.get("issues") or []
    has_starter_issues = bool(
        find_good_first_issues(issues) or find_help_wanted_issues(issues)
    )
    return {
        "repo": repo,
        "fetched_at": facts.get("fetched_at"),
        "overall": scoring["overall"],
        "verdict": verdict_for(
            scoring["overall"], archived=archived, has_starter_issues=has_starter_issues
        ),
        "categories": scoring["categories"],
        "checks": check_results,
        "first_steps": build_first_steps(facts),
    }
