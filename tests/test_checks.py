"""Tests for the rule-based repository checks."""

from datetime import datetime, timedelta, timezone

import pytest

from healthcheck.checks import (
    CATEGORIES,
    FAIL,
    PASS,
    WARN,
    find_good_first_issues,
    find_help_wanted_issues,
    is_good_first_label,
    is_help_wanted_label,
    run_checks,
)

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


def by_id(facts):
    return {check["id"]: check for check in run_checks(facts)}


def test_beginner_friendly_repo_passes_every_check(facts):
    results = run_checks(facts)

    assert len(results) == 16
    failing = [check for check in results if check["status"] != PASS]
    assert failing == []
    ids = [check["id"] for check in results]
    assert len(ids) == len(set(ids))
    assert {check["category"] for check in results} == {
        category["id"] for category in CATEGORIES
    }
    for check in results:
        assert set(check) == {
            "id",
            "category",
            "weight",
            "title",
            "status",
            "message",
            "advice",
        }
        assert check["message"]
        assert check["weight"] > 0


# ---------------------------------------------------------------------------
# Activity checks
# ---------------------------------------------------------------------------


def test_archived_repository_fails_not_archived(make_facts):
    checks = by_id(make_facts(repo={"archived": True}))
    check = checks["not_archived"]
    assert check["status"] == FAIL
    assert "archived" in check["message"].lower()
    assert check["advice"]


@pytest.mark.parametrize(
    ("days_ago", "expected"),
    [(0, PASS), (90, PASS), (91, WARN), (365, WARN), (366, FAIL)],
)
def test_recent_push_thresholds(make_facts, days_ago, expected):
    pushed = NOW - timedelta(days=days_ago)
    facts = make_facts(
        repo={"pushed_at": pushed.strftime("%Y-%m-%dT%H:%M:%SZ")}
    )
    check = by_id(facts)["recent_push"]
    assert check["status"] == expected


def test_missing_push_date_fails(make_facts):
    checks = by_id(make_facts(repo={"pushed_at": None}))
    assert checks["recent_push"]["status"] == FAIL


def test_recent_push_message_reads_in_plain_english(facts):
    message = by_id(facts)["recent_push"]["message"]
    assert "8 days ago" in message


@pytest.mark.parametrize(
    ("count", "capped", "expected"),
    [
        (0, False, FAIL),
        (1, False, WARN),
        (4, False, WARN),
        (5, False, PASS),
        (100, True, PASS),
    ],
)
def test_recent_commits_thresholds(make_facts, count, capped, expected):
    facts = make_facts(commits={"recent_count": count, "capped": capped})
    check = by_id(facts)["recent_commits"]
    assert check["status"] == expected
    if count == 100 and capped:
        assert "100+" in check["message"]


def test_issue_activity_with_no_issues_is_a_warning(make_facts):
    checks = by_id(make_facts(issues=[]))
    assert checks["recent_issue_activity"]["status"] == WARN


def test_issue_activity_with_only_old_issues_is_a_warning(make_facts):
    old_issue = {
        "number": 1,
        "title": "Old issue",
        "html_url": "https://github.com/octo/demo/issues/1",
        "labels": [],
        "updated_at": "2025-01-01T00:00:00Z",
    }
    checks = by_id(make_facts(issues=[old_issue]))
    assert checks["recent_issue_activity"]["status"] == WARN
    assert "year" in checks["recent_issue_activity"]["message"]


# ---------------------------------------------------------------------------
# Docs and setup checks
# ---------------------------------------------------------------------------


def test_missing_readme_fails_readme_and_setup_checks(make_facts):
    facts = make_facts(readme={"exists": False, "length": 0, "text": ""})
    checks = by_id(facts)
    assert checks["readme_exists"]["status"] == FAIL
    assert checks["readme_setup"]["status"] == FAIL


def test_short_readme_warns(make_facts):
    short = "# Demo\nToo short."
    facts = make_facts(
        readme={"exists": True, "length": len(short), "text": short}
    )
    checks = by_id(facts)
    assert checks["readme_exists"]["status"] == WARN
    assert checks["readme_setup"]["status"] == WARN


def test_readme_with_setup_keywords_passes(make_facts):
    text = (
        "# Demo\n\n"
        + "A small project for testing. " * 15
        + "\n\nTo run locally, use docker.\n"
    )
    facts = make_facts(
        readme={"exists": True, "length": len(text.strip()), "text": text}
    )
    checks = by_id(facts)
    assert checks["readme_exists"]["status"] == PASS
    assert checks["readme_setup"]["status"] == PASS


def test_missing_license_fails(make_facts):
    checks = by_id(make_facts(repo={"license": None}))
    assert checks["license"]["status"] == FAIL


@pytest.mark.parametrize(
    "manifest",
    ["requirements.txt", "web/package.json", "backend/pyproject.toml"],
)
def test_manifest_found_at_root_or_nested(make_facts, manifest):
    facts = make_facts(tree={"paths": [manifest, "README.md"]})
    check = by_id(facts)["dependency_manifest"]
    assert check["status"] == PASS
    assert manifest in check["message"]


def test_missing_manifest_fails_when_tree_is_complete(make_facts):
    facts = make_facts(tree={"paths": ["README.md", "src/app.py"]})
    assert by_id(facts)["dependency_manifest"]["status"] == FAIL


def test_tests_found_by_filename_without_tests_folder(make_facts):
    facts = make_facts(tree={"paths": ["README.md", "src/app.test.js"]})
    check = by_id(facts)["tests"]
    assert check["status"] == PASS
    assert "src/app.test.js" in check["message"]


def test_tests_found_inside_tests_folder(make_facts):
    facts = make_facts(tree={"paths": ["README.md", "tests/helper.py"]})
    assert by_id(facts)["tests"]["status"] == PASS


def test_missing_tests_fails_when_tree_is_complete(make_facts):
    facts = make_facts(
        tree={"paths": ["README.md", "requirements.txt", "src/app.py"]}
    )
    assert by_id(facts)["tests"]["status"] == FAIL


def test_incomplete_tree_warns_instead_of_failing(make_facts):
    facts = make_facts(
        tree={"available": False, "truncated": False, "paths": []}
    )
    checks = by_id(facts)
    for check_id in [
        "dependency_manifest",
        "tests",
        "issue_templates",
        "pr_template",
        "contributing_guide",
        "code_of_conduct",
    ]:
        assert checks[check_id]["status"] == WARN, check_id


def test_truncated_tree_warns_instead_of_failing(make_facts):
    facts = make_facts(
        tree={"available": True, "truncated": True, "paths": ["README.md"]}
    )
    assert by_id(facts)["tests"]["status"] == WARN


# ---------------------------------------------------------------------------
# Beginner-friendly checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "label",
    [
        "good first issue",
        "Good-First-Issue",
        "good first issue :)",
        "good first bug",
        "first-timers-only",
        "beginner friendly",
        "starter issue",
    ],
)
def test_good_first_label_variants(label):
    assert is_good_first_label(label)


@pytest.mark.parametrize(
    "label", ["bug", "help wanted", "documentation", "priority: high"]
)
def test_non_good_first_labels(label):
    assert not is_good_first_label(label)


@pytest.mark.parametrize("label", ["help wanted", "Help-Wanted", "help wanted :)"])
def test_help_wanted_label_variants(label):
    assert is_help_wanted_label(label)


@pytest.mark.parametrize("label", ["bug", "good first issue", "enhancement"])
def test_non_help_wanted_labels(label):
    assert not is_help_wanted_label(label)


def test_issue_label_filters():
    issues = [
        {"number": 1, "labels": ["Good First Issue", "docs"]},
        {"number": 2, "labels": ["help wanted"]},
        {"number": 3, "labels": ["bug"]},
        {"number": 4, "labels": []},
    ]
    assert [issue["number"] for issue in find_good_first_issues(issues)] == [1]
    assert [issue["number"] for issue in find_help_wanted_issues(issues)] == [2]


def test_no_good_first_issues_fails_but_help_wanted_warns(make_facts):
    plain_issue = {
        "number": 1,
        "title": "Bug",
        "html_url": "https://github.com/octo/demo/issues/1",
        "labels": ["bug"],
        "updated_at": "2026-12-20T00:00:00Z",
    }
    checks = by_id(make_facts(issues=[plain_issue]))
    assert checks["good_first_issues"]["status"] == FAIL
    assert checks["help_wanted_issues"]["status"] == WARN
    assert checks["recent_issue_activity"]["status"] == PASS


def test_templates_found_in_alternate_locations(make_facts):
    facts = make_facts(
        tree={
            "paths": [
                "README.md",
                ".github/ISSUE_TEMPLATE.md",
                "PULL_REQUEST_TEMPLATE.md",
            ]
        }
    )
    checks = by_id(facts)
    assert checks["issue_templates"]["status"] == PASS
    assert checks["pr_template"]["status"] == PASS


def test_contributing_mention_in_readme_is_only_a_warning(make_facts):
    text = "# Demo\n\n" + "Info about the project. " * 20 + "\n\nSee our contributing notes below.\n"
    facts = make_facts(
        tree={"paths": ["README.md"]},
        readme={"exists": True, "length": len(text.strip()), "text": text},
    )
    checks = by_id(facts)
    assert checks["contributing_guide"]["status"] == WARN
    assert "contributing" in checks["contributing_guide"]["message"].lower()


def test_missing_contributing_guide_fails(make_facts):
    facts = make_facts(
        tree={"paths": ["README.md", "requirements.txt", "tests/test_a.py"]}
    )
    checks = by_id(facts)
    assert checks["contributing_guide"]["status"] == FAIL
    assert checks["code_of_conduct"]["status"] == WARN


def test_repo_without_description_warns(make_facts):
    checks = by_id(make_facts(repo={"description": ""}))
    assert checks["repo_description"]["status"] == WARN


def test_empty_repository_does_not_crash(make_facts):
    facts = make_facts(
        repo={
            "description": "",
            "license": None,
            "pushed_at": None,
            "archived": False,
        },
        readme={"exists": False, "length": 0, "text": ""},
        tree={"available": False, "truncated": False, "paths": []},
        issues=[],
        commits={"recent_count": 0, "capped": False},
    )
    checks = by_id(facts)
    assert checks["not_archived"]["status"] == PASS
    assert checks["recent_push"]["status"] == FAIL
    assert checks["recent_commits"]["status"] == FAIL
    assert checks["readme_exists"]["status"] == FAIL
    assert checks["good_first_issues"]["status"] == FAIL
    assert checks["dependency_manifest"]["status"] == WARN
