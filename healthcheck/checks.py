"""Rule-based checks that turn collected repository facts into findings.

Every check answers one small question a beginner cares about and returns a
dict with a status (pass / warn / fail), a weight, a plain-English message
and optional advice. Checks never make network calls: they only read the
``facts`` dictionary built by ``collector.collect_facts``.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

PASS = "pass"
WARN = "warn"
FAIL = "fail"

# Category weights decide how much each category counts in the final 0-100
# score. Check weights work the same way inside their category.
CATEGORIES = (
    {"id": "activity", "label": "Alive & Active", "weight": 25},
    {"id": "docs", "label": "Docs & Setup", "weight": 35},
    {"id": "beginner", "label": "Beginner-Friendly", "weight": 40},
)

RECENT_DAYS = 90
STALE_DAYS = 365
README_MIN_CHARS = 300

# Labels (normalized to lowercase letters and digits) that signal a task is
# meant for newcomers. Matching is by substring, so "good first issue",
# "Good-First-Issue" and "good first issue :)" all match.
GOOD_FIRST_ALIASES = (
    "goodfirstissue",
    "goodfirstbug",
    "firsttimers",
    "beginnerfriendly",
    "beginner",
    "starterissue",
)

# Dependency / project files, compared by lowercase file name anywhere in the
# repository (so folders like "backend/requirements.txt" also count).
_MANIFEST_FILES = frozenset(
    {
        "package.json",
        "requirements.txt",
        "pyproject.toml",
        "setup.py",
        "pipfile",
        "cargo.toml",
        "go.mod",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "gemfile",
        "composer.json",
        "pubspec.yaml",
        "cmakelists.txt",
        "mix.exs",
        "package.swift",
        "deno.json",
    }
)

_SETUP_KEYWORDS = re.compile(
    r"\b(install|installation|setup|set up|getting started|quick ?start|"
    r"usage|how to run|run locally|running locally|pip install|npm install|"
    r"yarn install|docker|build)\b",
    re.IGNORECASE,
)

_TEST_DIR_NAMES = frozenset({"test", "tests", "__tests__", "spec", "specs"})

_README_RE = re.compile(r"^readme(\.[a-z0-9]+)?$")
_CONTRIBUTING_RE = re.compile(r"^contributing(\.[a-z0-9]+)?$")
_CODE_OF_CONDUCT_RE = re.compile(r"^code[_-]of[_-]conduct(\.[a-z0-9]+)?$")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _check(
    check_id: str,
    category: str,
    weight: int,
    title: str,
    status: str,
    message: str,
    advice: str | None = None,
) -> dict[str, Any]:
    return {
        "id": check_id,
        "category": category,
        "weight": weight,
        "title": title,
        "status": status,
        "message": message,
        "advice": advice,
    }


def normalize_label(name: str) -> str:
    """Lowercase a label and keep only letters and digits."""
    return re.sub(r"[^a-z0-9]+", "", str(name).lower())


def is_good_first_label(label: str) -> bool:
    normalized = normalize_label(label)
    return any(alias in normalized for alias in GOOD_FIRST_ALIASES)


def is_help_wanted_label(label: str) -> bool:
    return "helpwanted" in normalize_label(label)


def find_good_first_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        issue
        for issue in issues
        if any(is_good_first_label(label) for label in issue.get("labels", []))
    ]


def find_help_wanted_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        issue
        for issue in issues
        if any(is_help_wanted_label(label) for label in issue.get("labels", []))
    ]


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1].lower()


def _prefer_root(paths: list[str]) -> list[str]:
    """Sort matches so root-level files come first, then shorter paths."""
    return sorted(paths, key=lambda path: ("/" in path, len(path)))


def find_readme_file(paths: list[str]) -> str | None:
    matches = [path for path in paths if _README_RE.fullmatch(_basename(path))]
    return _prefer_root(matches)[0] if matches else None


def find_contributing_file(paths: list[str]) -> str | None:
    matches = [
        path for path in paths if _CONTRIBUTING_RE.fullmatch(_basename(path))
    ]
    return _prefer_root(matches)[0] if matches else None


def find_manifest_file(paths: list[str]) -> str | None:
    matches = [path for path in paths if _basename(path) in _MANIFEST_FILES]
    return _prefer_root(matches)[0] if matches else None


def _looks_like_test_file(filename: str) -> bool:
    lower = filename.lower()
    if lower.startswith(("test_", "test.", "tests.")):
        return True
    if any(part in lower for part in ("_test.", ".test.", ".spec.", "_spec.")):
        return True
    return lower.endswith(
        ("test.java", "tests.java", "test.cs", "tests.cs", "test.kt", "tests.kt")
    )


def find_test_file(paths: list[str]) -> str | None:
    # First prefer files whose name follows a test naming pattern.
    for path in _prefer_root(paths):
        if _looks_like_test_file(path.rsplit("/", 1)[-1]):
            return path
    # Otherwise accept any file inside a test/spec folder.
    for path in _prefer_root(paths):
        parts = path.split("/")
        if any(part.lower() in _TEST_DIR_NAMES for part in parts[:-1]):
            return path
    return None


def _has_issue_template(paths: list[str]) -> bool:
    for path in paths:
        lower = path.lower()
        if lower.startswith(".github/issue_template/") or lower in (
            ".github/issue_template.md",
            "issue_template.md",
        ):
            return True
    return False


def _has_pr_template(paths: list[str]) -> bool:
    for path in paths:
        lower = path.lower()
        if (
            _basename(path) == "pull_request_template.md"
            or lower.startswith(".github/pull_request_template/")
        ):
            return True
    return False


def _has_code_of_conduct(paths: list[str]) -> bool:
    return any(
        _CODE_OF_CONDUCT_RE.fullmatch(_basename(path)) for path in paths
    )


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _reference_time(facts: dict[str, Any]) -> datetime:
    """Use the collection time from the facts so results stay deterministic."""
    return _parse_time(facts.get("fetched_at")) or datetime.now(timezone.utc)


def _days_since(value: Any, now: datetime) -> int | None:
    parsed = _parse_time(value)
    if parsed is None:
        return None
    return max(0, (now - parsed).days)


def _ago(days: int) -> str:
    if days <= 0:
        return "today"
    if days == 1:
        return "1 day ago"
    if days < 60:
        return f"{days} days ago"
    if days < STALE_DAYS:
        months = max(1, round(days / 30))
        unit = "month" if months == 1 else "months"
        return f"about {months} {unit} ago"
    years = max(1, round(days / STALE_DAYS))
    unit = "year" if years == 1 else "years"
    return f"{years} {unit} ago"


def _tree_paths(facts: dict[str, Any]) -> list[str]:
    tree = facts.get("tree") or {}
    paths = tree.get("paths")
    return list(paths) if isinstance(paths, list) else []


def _tree_incomplete(facts: dict[str, Any]) -> bool:
    tree = facts.get("tree") or {}
    return not tree.get("available") or bool(tree.get("truncated"))


# ---------------------------------------------------------------------------
# Category: Alive & Active
# ---------------------------------------------------------------------------


def _check_not_archived(facts: dict[str, Any]) -> dict[str, Any]:
    archived = bool((facts.get("repo") or {}).get("archived"))
    if archived:
        return _check(
            "not_archived",
            "activity",
            4,
            "Not archived",
            FAIL,
            "This repository is archived (read-only). You can learn from its code, "
            "but you cannot open issues or pull requests.",
            "Pick a different repository that is still being maintained.",
        )
    return _check(
        "not_archived",
        "activity",
        4,
        "Not archived",
        PASS,
        "This repository is not archived, so contributions are still possible.",
    )


def _check_recent_push(facts: dict[str, Any]) -> dict[str, Any]:
    days = _days_since((facts.get("repo") or {}).get("pushed_at"), _reference_time(facts))
    if days is None:
        return _check(
            "recent_push",
            "activity",
            5,
            "Recent activity",
            FAIL,
            "No last-push date was found. The project may never have been used.",
            "Pick a repository with recent activity.",
        )
    if days <= RECENT_DAYS:
        return _check(
            "recent_push",
            "activity",
            5,
            "Recent activity",
            PASS,
            f"Last push was {_ago(days)}. The project looks active.",
        )
    if days <= STALE_DAYS:
        return _check(
            "recent_push",
            "activity",
            5,
            "Recent activity",
            WARN,
            f"Last push was {_ago(days)}. The project may respond slowly to contributions.",
            "Check whether maintainers are still replying to recent issues and pull requests.",
        )
    return _check(
        "recent_push",
        "activity",
        5,
        "Recent activity",
        FAIL,
        f"Last push was {_ago(days)}. The project looks inactive.",
        "It is probably easier to find a more active project for your first contribution.",
    )


def _check_recent_commits(facts: dict[str, Any]) -> dict[str, Any]:
    commits = facts.get("commits") or {}
    count = int(commits.get("recent_count") or 0)
    window = int(commits.get("window_days") or RECENT_DAYS)
    if count >= 5:
        amount = f"{count}+" if commits.get("capped") else str(count)
        return _check(
            "recent_commits",
            "activity",
            5,
            "Recent commits",
            PASS,
            f"{amount} commits in the last {window} days. The project is under active development.",
        )
    if count >= 1:
        commit_text = "1 commit" if count == 1 else f"{count} commits"
        return _check(
            "recent_commits",
            "activity",
            5,
            "Recent commits",
            WARN,
            f"Only {commit_text} in the last {window} days. Development is slow.",
            "Check whether maintainers reply to issues before investing your time.",
        )
    return _check(
        "recent_commits",
        "activity",
        5,
        "Recent commits",
        FAIL,
        f"No commits in the last {window} days. The project looks inactive.",
        "Look for a more active project for your first contribution.",
    )


def _check_recent_issue_activity(facts: dict[str, Any]) -> dict[str, Any]:
    issues = facts.get("issues") or []
    if not issues:
        return _check(
            "recent_issue_activity",
            "activity",
            4,
            "Issue activity",
            WARN,
            "No open issues were found, so there is nothing listed to pick up right now.",
            "You could suggest an improvement yourself or look at another repository.",
        )
    now = _reference_time(facts)
    days = [
        day
        for day in (_days_since(issue.get("updated_at"), now) for issue in issues)
        if day is not None
    ]
    if not days:
        return _check(
            "recent_issue_activity",
            "activity",
            4,
            "Issue activity",
            WARN,
            "Open issues were found, but none had a readable update time.",
        )
    latest = min(days)
    if latest <= RECENT_DAYS:
        return _check(
            "recent_issue_activity",
            "activity",
            4,
            "Issue activity",
            PASS,
            f"Open issues were updated {_ago(latest)}. Maintainers seem to be watching the issue tracker.",
        )
    return _check(
        "recent_issue_activity",
        "activity",
        4,
        "Issue activity",
        WARN,
        f"The most recently updated open issue was updated {_ago(latest)}. Replies may be slow.",
        "Check recent comments to see whether maintainers are still responding.",
    )


# ---------------------------------------------------------------------------
# Category: Docs & Setup
# ---------------------------------------------------------------------------


def _check_readme_exists(facts: dict[str, Any]) -> dict[str, Any]:
    readme = facts.get("readme") or {}
    exists = bool(readme.get("exists"))
    length = int(readme.get("length") or 0)
    if exists and length >= README_MIN_CHARS:
        return _check(
            "readme_exists",
            "docs",
            7,
            "README",
            PASS,
            f"README found ({length} characters). It is a good place to understand the project.",
        )
    if exists:
        return _check(
            "readme_exists",
            "docs",
            7,
            "README",
            WARN,
            f"README found, but it is very short ({length} characters). You may still have questions.",
            "Read it, then ask maintainers about anything that is unclear.",
        )
    return _check(
        "readme_exists",
        "docs",
        7,
        "README",
        FAIL,
        "No README was found. It is hard to know what the project does or how to use it.",
        "You could ask maintainers, but starting with a documented project is easier.",
    )


def _check_readme_setup(facts: dict[str, Any]) -> dict[str, Any]:
    readme = facts.get("readme") or {}
    text = str(readme.get("text") or "")
    if not readme.get("exists") or not text.strip():
        return _check(
            "readme_setup",
            "docs",
            6,
            "Setup instructions",
            FAIL,
            "No README, so there are no setup instructions to follow.",
            "Starting with a documented project makes it easier to run the code.",
        )
    match = _SETUP_KEYWORDS.search(text)
    if match:
        return _check(
            "readme_setup",
            "docs",
            6,
            "Setup instructions",
            PASS,
            f'The README mentions "{match.group(0)}", so it likely explains how to install or run the project.',
        )
    return _check(
        "readme_setup",
        "docs",
        6,
        "Setup instructions",
        WARN,
        "The README does not obviously mention installation, setup, or usage. "
        "You may need to ask how to run the project.",
        "Look for setup notes, or open a friendly issue asking how to get started.",
    )


def _check_license(facts: dict[str, Any]) -> dict[str, Any]:
    license_name = (facts.get("repo") or {}).get("license")
    if license_name:
        return _check(
            "license",
            "docs",
            5,
            "License",
            PASS,
            f"License detected: {license_name}. You know how the code may be used and shared.",
        )
    return _check(
        "license",
        "docs",
        5,
        "License",
        FAIL,
        "No license was detected. It is legally unclear how the code may be used or shared.",
        "Prefer projects that have a license, or ask maintainers to add one.",
    )


def _check_manifest(facts: dict[str, Any]) -> dict[str, Any]:
    manifest = find_manifest_file(_tree_paths(facts))
    if manifest:
        return _check(
            "dependency_manifest",
            "docs",
            5,
            "Dependency file",
            PASS,
            f"Found {manifest}. The project shows how its dependencies are installed.",
        )
    if _tree_incomplete(facts):
        return _check(
            "dependency_manifest",
            "docs",
            5,
            "Dependency file",
            WARN,
            "Couldn't check for dependency files because GitHub didn't return the complete file list.",
        )
    return _check(
        "dependency_manifest",
        "docs",
        5,
        "Dependency file",
        FAIL,
        "No dependency manifest was found (like requirements.txt or package.json). "
        "It may be unclear how to install and run the project.",
        "Check the README for setup steps, or ask maintainers.",
    )


def _check_tests(facts: dict[str, Any]) -> dict[str, Any]:
    test_file = find_test_file(_tree_paths(facts))
    if test_file:
        return _check(
            "tests",
            "docs",
            5,
            "Tests",
            PASS,
            f"Tests look present (for example {test_file}). "
            "That is a good sign the project takes quality seriously.",
        )
    if _tree_incomplete(facts):
        return _check(
            "tests",
            "docs",
            5,
            "Tests",
            WARN,
            "Couldn't check for tests because GitHub didn't return the complete file list.",
        )
    return _check(
        "tests",
        "docs",
        5,
        "Tests",
        FAIL,
        "No tests folder or test files were spotted. Changes may be riskier and harder to verify.",
        "Ask maintainers how they test changes, or start with a documentation issue.",
    )


# ---------------------------------------------------------------------------
# Category: Beginner-Friendly
# ---------------------------------------------------------------------------


def _check_good_first_issues(facts: dict[str, Any]) -> dict[str, Any]:
    good_issues = find_good_first_issues(facts.get("issues") or [])
    if good_issues:
        count = len(good_issues)
        word = "issue" if count == 1 else "issues"
        return _check(
            "good_first_issues",
            "beginner",
            12,
            "Starter issues",
            PASS,
            f"Found {count} open {word} labeled for beginners (like good first issue). "
            "That is a clear place to start.",
            "Open one, read it fully, and comment to say you would like to work on it.",
        )
    return _check(
        "good_first_issues",
        "beginner",
        12,
        "Starter issues",
        FAIL,
        "No open issues labeled good first issue (or similar) were found. "
        "It may be harder to know what to work on.",
        "Look at help wanted issues, or ask maintainers where a beginner can help.",
    )


def _check_help_wanted(facts: dict[str, Any]) -> dict[str, Any]:
    help_wanted = find_help_wanted_issues(facts.get("issues") or [])
    if help_wanted:
        count = len(help_wanted)
        word = "issue" if count == 1 else "issues"
        return _check(
            "help_wanted_issues",
            "beginner",
            5,
            "Help wanted issues",
            PASS,
            f"Found {count} open {word} labeled help wanted. Maintainers are asking for help.",
        )
    return _check(
        "help_wanted_issues",
        "beginner",
        5,
        "Help wanted issues",
        WARN,
        "No open issues labeled help wanted were found. Not every project uses this label.",
        "This matters less than the good first issue check.",
    )


def _check_issue_templates(facts: dict[str, Any]) -> dict[str, Any]:
    if _has_issue_template(_tree_paths(facts)):
        return _check(
            "issue_templates",
            "beginner",
            4,
            "Issue templates",
            PASS,
            "Issue templates found. The project makes it easy to report a bug or ask a question.",
        )
    if _tree_incomplete(facts):
        return _check(
            "issue_templates",
            "beginner",
            4,
            "Issue templates",
            WARN,
            "Couldn't check for issue templates because GitHub didn't return the complete file list.",
        )
    return _check(
        "issue_templates",
        "beginner",
        4,
        "Issue templates",
        WARN,
        "No issue templates were found. Opening an issue may feel a little harder.",
        "Look for an existing issue or the contributing guide before opening a new one.",
    )


def _check_pr_template(facts: dict[str, Any]) -> dict[str, Any]:
    if _has_pr_template(_tree_paths(facts)):
        return _check(
            "pr_template",
            "beginner",
            3,
            "Pull request template",
            PASS,
            "Pull request template found. The project explains what a good contribution should include.",
        )
    if _tree_incomplete(facts):
        return _check(
            "pr_template",
            "beginner",
            3,
            "Pull request template",
            WARN,
            "Couldn't check for a pull request template because GitHub didn't return the complete file list.",
        )
    return _check(
        "pr_template",
        "beginner",
        3,
        "Pull request template",
        WARN,
        "No pull request template was found. It is not required, but it means one less hint "
        "about what reviewers expect.",
    )


def _check_contributing(facts: dict[str, Any]) -> dict[str, Any]:
    contributing = find_contributing_file(_tree_paths(facts))
    if contributing:
        return _check(
            "contributing_guide",
            "beginner",
            5,
            "Contributing guide",
            PASS,
            f"Found {contributing}. The project explains how to contribute.",
        )
    readme_text = str((facts.get("readme") or {}).get("text") or "")
    if re.search(r"\bcontributing\b", readme_text, re.IGNORECASE):
        return _check(
            "contributing_guide",
            "beginner",
            5,
            "Contributing guide",
            WARN,
            "The README mentions contributing, but no CONTRIBUTING file was found. "
            "The guidelines may be brief.",
            "Read the README section carefully, or ask maintainers how they prefer contributions.",
        )
    if _tree_incomplete(facts):
        return _check(
            "contributing_guide",
            "beginner",
            5,
            "Contributing guide",
            WARN,
            "Couldn't check for a CONTRIBUTING guide because GitHub didn't return the complete file list.",
        )
    return _check(
        "contributing_guide",
        "beginner",
        5,
        "Contributing guide",
        FAIL,
        "No CONTRIBUTING guide was found. You may have to guess the project's process "
        "for issues and pull requests.",
        "Ask maintainers how they like to receive contributions, or prefer a project with a guide.",
    )


def _check_code_of_conduct(facts: dict[str, Any]) -> dict[str, Any]:
    if _has_code_of_conduct(_tree_paths(facts)):
        return _check(
            "code_of_conduct",
            "beginner",
            3,
            "Code of conduct",
            PASS,
            "Code of conduct found. The community has written down how it expects people to behave.",
        )
    if _tree_incomplete(facts):
        return _check(
            "code_of_conduct",
            "beginner",
            3,
            "Code of conduct",
            WARN,
            "Couldn't check for a code of conduct because GitHub didn't return the complete file list.",
        )
    return _check(
        "code_of_conduct",
        "beginner",
        3,
        "Code of conduct",
        WARN,
        "No code of conduct was found. It is not required, but it is a good sign of a welcoming community.",
    )


def _check_repo_description(facts: dict[str, Any]) -> dict[str, Any]:
    description = str((facts.get("repo") or {}).get("description") or "").strip()
    if description:
        short = description if len(description) <= 100 else description[:97].rstrip() + "..."
        return _check(
            "repo_description",
            "beginner",
            3,
            "Project description",
            PASS,
            f'The repository description says: "{short}"',
        )
    return _check(
        "repo_description",
        "beginner",
        3,
        "Project description",
        WARN,
        "The repository has no description. It is harder to tell what it is about at a glance.",
        "Read the README first to confirm what the project does.",
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def run_checks(facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Run every check against collected facts and return the results."""
    return [
        _check_not_archived(facts),
        _check_recent_push(facts),
        _check_recent_commits(facts),
        _check_recent_issue_activity(facts),
        _check_readme_exists(facts),
        _check_readme_setup(facts),
        _check_license(facts),
        _check_manifest(facts),
        _check_tests(facts),
        _check_good_first_issues(facts),
        _check_help_wanted(facts),
        _check_issue_templates(facts),
        _check_pr_template(facts),
        _check_contributing(facts),
        _check_code_of_conduct(facts),
        _check_repo_description(facts),
    ]
