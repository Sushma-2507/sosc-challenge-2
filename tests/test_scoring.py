"""Tests for scoring, verdicts, first steps and the final report."""

import pytest

from healthcheck.checks import FAIL, PASS, WARN, run_checks
from healthcheck.scoring import (
    build_first_steps,
    build_report,
    score_checks,
    verdict_for,
)


def make_check(category, weight, status):
    return {"category": category, "weight": weight, "status": status}


# ---------------------------------------------------------------------------
# Score calculation
# ---------------------------------------------------------------------------


def test_score_checks_computes_weighted_category_and_overall_scores():
    checks = [
        make_check("activity", 10, PASS),
        make_check("activity", 10, FAIL),
        make_check("docs", 10, WARN),
        make_check("beginner", 10, PASS),
    ]
    result = score_checks(checks)
    by_category = {c["id"]: c for c in result["categories"]}

    assert by_category["activity"] == {
        "id": "activity",
        "label": "Alive & Active",
        "weight": 25,
        "score": 50,
        "passed": 1,
        "total": 2,
    }
    assert by_category["docs"]["score"] == 50
    assert by_category["beginner"]["score"] == 100
    # 0.25 * 50 + 0.35 * 50 + 0.40 * 100 = 70
    assert result["overall"] == 70


def test_score_checks_with_no_checks_is_zero():
    result = score_checks([])
    assert result["overall"] == 0
    assert all(category["score"] == 0 for category in result["categories"])


def test_beginner_friendly_fixture_scores_100(facts):
    result = score_checks(run_checks(facts))
    assert result["overall"] == 100
    assert [category["score"] for category in result["categories"]] == [100, 100, 100]


# ---------------------------------------------------------------------------
# Verdicts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overall", "label", "tone"),
    [
        (100, "Great place to start", "good"),
        (80, "Great place to start", "good"),
        (79, "Good, but check the gaps", "ok"),
        (60, "Good, but check the gaps", "ok"),
        (59, "A bit risky for a first contribution", "warn"),
        (40, "A bit risky for a first contribution", "warn"),
        (39, "Not beginner-friendly right now", "bad"),
        (0, "Not beginner-friendly right now", "bad"),
    ],
)
def test_verdict_thresholds(overall, label, tone):
    verdict = verdict_for(overall)
    assert verdict["label"] == label
    assert verdict["tone"] == tone
    assert verdict["summary"]


def test_archived_verdict_overrides_high_score():
    verdict = verdict_for(95, archived=True)
    assert verdict["label"] == "Archived - read-only"
    assert verdict["tone"] == "bad"
    assert "archived" in verdict["summary"].lower()


def test_high_score_without_starter_issues_is_not_called_great():
    verdict = verdict_for(90, has_starter_issues=False)
    assert verdict["label"] == "Good, but check the gaps"
    assert verdict["tone"] == "ok"
    assert "labeled for beginners" in verdict["summary"].lower()


# ---------------------------------------------------------------------------
# First steps
# ---------------------------------------------------------------------------


def test_first_steps_for_beginner_friendly_repo(facts):
    steps = build_first_steps(facts)

    assert len(steps) == 4
    assert steps[0]["links"][0]["url"] == (
        "https://github.com/octo/demo/blob/main/README.md"
    )
    assert steps[1]["links"][0]["url"] == (
        "https://github.com/octo/demo/blob/main/CONTRIBUTING.md"
    )
    assert steps[2]["links"][0]["url"] == (
        "https://github.com/octo/demo/blob/main/requirements.txt"
    )

    starter_links = steps[3]["links"]
    assert len(starter_links) == 1
    assert starter_links[0]["url"] == "https://github.com/octo/demo/issues/10"
    assert "#10" in starter_links[0]["label"]
    assert "Fix typo in docs" in starter_links[0]["label"]


def test_first_steps_use_help_wanted_when_no_good_first_issues(make_facts):
    facts = make_facts(
        issues=[
            {
                "number": 11,
                "title": "Add Windows setup notes",
                "html_url": "https://github.com/octo/demo/issues/11",
                "labels": ["help wanted"],
                "updated_at": "2026-12-10T00:00:00Z",
            }
        ]
    )
    steps = build_first_steps(facts)

    assert len(steps) == 4
    assert steps[3]["links"][0]["url"] == "https://github.com/octo/demo/issues/11"
    assert "help wanted" in steps[3]["detail"].lower()


def test_first_steps_when_no_issues_exist(make_facts):
    steps = build_first_steps(make_facts(issues=[]))

    assert len(steps) == 4
    assert steps[3]["links"] == []
    assert "asking" in steps[3]["detail"].lower()


def test_first_steps_for_archived_repo_has_single_step(make_facts):
    steps = build_first_steps(make_facts(repo={"archived": True}))

    assert len(steps) == 1
    assert "archived" in steps[0]["title"].lower()
    assert steps[0]["links"] == []


def test_first_steps_urls_are_encoded(make_facts):
    facts = make_facts(
        tree={"paths": ["README.md", "my app/requirements.txt"]},
        repo={"default_branch": "release/1.0"},
    )
    steps = build_first_steps(facts)

    assert steps[0]["links"][0]["url"] == (
        "https://github.com/octo/demo/blob/release%2F1.0/README.md"
    )
    assert steps[2]["links"][0]["url"] == (
        "https://github.com/octo/demo/blob/release%2F1.0/my%20app/requirements.txt"
    )


def test_first_steps_when_files_missing_do_not_emit_broken_links(make_facts):
    facts = make_facts(
        readme={"exists": False, "length": 0, "text": ""},
        tree={"available": False, "truncated": False, "paths": []},
        issues=[],
    )
    steps = build_first_steps(facts)

    assert len(steps) == 4
    for step in steps:
        for link in step["links"]:
            assert link["url"].startswith("https://")
            assert "None" not in link["url"]
    assert steps[1]["links"] == []
    assert steps[2]["links"] == []


# ---------------------------------------------------------------------------
# Final report
# ---------------------------------------------------------------------------


def test_build_report_structure(facts):
    report = build_report(facts)

    assert set(report) == {
        "repo",
        "fetched_at",
        "overall",
        "verdict",
        "categories",
        "checks",
        "first_steps",
    }
    assert report["overall"] == 100
    assert report["verdict"]["label"] == "Great place to start"
    assert [c["id"] for c in report["categories"]] == [
        "activity",
        "docs",
        "beginner",
    ]
    assert len(report["checks"]) == 16
    assert len(report["first_steps"]) == 4


def test_build_report_for_archived_repo_shows_archived_verdict(make_facts):
    report = build_report(make_facts(repo={"archived": True}))

    assert report["verdict"]["label"] == "Archived - read-only"
    assert report["first_steps"][0]["title"] == "This repository is archived"


def test_report_without_starter_issues_shows_cautious_verdict(make_facts):
    facts = make_facts(
        issues=[
            {
                "number": 12,
                "title": "Crash when file is missing",
                "html_url": "https://github.com/octo/demo/issues/12",
                "labels": ["bug"],
                "updated_at": "2026-12-20T00:00:00Z",
            }
        ]
    )
    report = build_report(facts)

    assert report["overall"] >= 80
    assert report["verdict"]["label"] == "Good, but check the gaps"
    assert report["verdict"]["tone"] == "ok"


def test_build_report_for_empty_repo_is_not_beginner_friendly(make_facts):
    facts = make_facts(
        repo={"description": "", "license": None, "pushed_at": None},
        readme={"exists": False, "length": 0, "text": ""},
        tree={"available": False, "truncated": False, "paths": []},
        issues=[],
        commits={"recent_count": 0, "capped": False},
    )
    report = build_report(facts)

    assert report["verdict"]["label"] == "Not beginner-friendly right now"
    statuses = {check["id"]: check["status"] for check in report["checks"]}
    assert statuses["readme_exists"] == FAIL
    assert statuses["good_first_issues"] == FAIL
    assert statuses["dependency_manifest"] == WARN
    assert report["first_steps"][0]["title"] == "1. Understand the project"
