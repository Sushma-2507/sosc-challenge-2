# Repo Health Checker

A beginner-friendly web dashboard that answers one question:

> **Which open source repository should I start contributing to, and what should I do first?**

Paste a public GitHub link (or just `owner/repo`) and get a **0–100 beginner-readiness score**, a plain-English verdict, a checklist that explains every point, and a step-by-step "Your first steps" plan with real links to the README, contribution guide, setup files, and open starter issues.

Built for the **SOSC Round 2 challenge** (theme: a small tool that makes open source easier for beginners) with Python, Flask, plain HTML/CSS/JavaScript, and **no build step or database**.

![Repo Health Checker home page](docs/screenshot-home.png)

*Example report — `pallets/flask`. The score is 82, but the verdict is "Good, but check the gaps" because there are no open issues labeled for beginners.*

![Example report for pallets/flask](docs/screenshot-report.png)

## Contents

- [The problem](#the-problem)
- [What it does](#what-it-does)
- [Run it on your computer (every step)](#run-it-on-your-computer-every-step)
- [What the checks are](#what-the-checks-are)
- [How the score and verdict work](#how-the-score-and-verdict-work)
- [Where "Your first steps" comes from](#where-your-first-steps-comes-from)
- [API](#api)
- [Rate limits and the optional GitHub token](#rate-limits-and-the-optional-github-token)
- [Project structure](#project-structure)
- [Tests](#tests)
- [Limitations and honest notes](#limitations-and-honest-notes)
- [How AI was used](#how-ai-was-used)

## The problem

When you are new to open source, picking a repository is surprisingly hard. Stars do not tell you whether a project:

- is still maintained, or is archived and read-only;
- explains how to install, run, and contribute;
- has open issues that are actually meant for newcomers;
- welcomes beginners with a contributing guide and issue templates.

A beginner can spend an hour reading a project only to discover there is no `good first issue`, no setup instructions, or that it was archived two years ago. **Repo Health Checker does those checks for you in one shot** — and instead of just giving a number, it tells you *why* and *what to do next*.

## What it does

- Accepts a full GitHub link, `github.com/owner/repo`, `owner/repo`, or a clone URL such as `git@github.com:owner/repo.git`. Extra parts like `/issues` or `/tree/main` are ignored.
- Runs **16 simple, transparent rules** in three areas:
  - **Alive & Active** (25% of the score)
  - **Docs & Setup** (35% of the score)
  - **Beginner-Friendly** (40% of the score)
- Shows a **score ring**, a **verdict**, **per-area scores**, a **full checklist** (Pass / Warning / Needs work, with an explanation and a tip for each), and a **4-step action plan** with clickable links (up to 5 starter issues).
- Handles special cases honestly:
  - **Archived repositories** get a red "Archived - read-only" verdict no matter how good the rest looks.
  - **Empty repositories** do not crash.
  - **Very large repositories** whose file list GitHub truncates get "couldn't check" warnings instead of unfair failures.
  - **Friendly errors** for invalid links, missing or private repositories, GitHub rate limits, and network problems.
- **Caches results for 5 minutes** in memory, so checking the same repo again is instant and costs no extra API calls. The "Check again (fresh data)" button skips the cache.
- **Shareable URLs**: a report lives at `/?repo=owner/name`, so reloading or sending the link restores the same report.
- **Optional**: set a `GITHUB_TOKEN` environment variable to raise GitHub's request limit (see below).
- No GitHub login, API key, or npm install is needed to try it.

## Run it on your computer (every step)

### What you need

- **Python 3.10 or newer** (built and tested with Python 3.14; older 3.x versions are not tested).
- An internet connection (the app calls the public GitHub API).
- A terminal: **PowerShell** on Windows, or **Terminal** on macOS/Linux.
- **Git** is optional — you can download the code as a ZIP instead.

### Step 1 — Get the code

**Option A: with Git**

```bash
git clone https://github.com/Sushma-2507/sosc-challenge-2.git
cd sosc-challenge-2
```

**Option B: without Git**

On the GitHub page, click **Code → Download ZIP**, extract it, open a terminal in that folder, and continue below.

### Step 2 — Create and activate a virtual environment

A virtual environment is a private folder for this project's Python packages. It keeps your computer's other Python projects untouched.

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

If PowerShell says running scripts is disabled, allow it for this terminal window only, then try again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

If activation still does not work, skip it. In the remaining steps, type `.venv\Scripts\python.exe` instead of `python`.

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

When activation works, your prompt starts with `(.venv)`.

> If `python` is not found on Windows, try `py -3` instead of `python` (for example `py -3 -m venv .venv`).

### Step 3 — Install the dependencies

```bash
python -m pip install -r requirements.txt
```

This installs Flask (web server), requests (GitHub API calls), and pytest (tests).

### Step 4 — Run the tests (optional, but a good check)

```bash
python -m pytest -q
```

The tests never touch GitHub — they use fake API responses — so they work offline. The last line should report **all tests passed** (148 at the time of writing).

### Step 5 — Start the app

```bash
python app.py
```

Wait for a line like:

```text
 * Running on http://127.0.0.1:5000
```

Keep this terminal window open while you use the app. **Stop the server** later by pressing `Ctrl+C` in that terminal.

### Step 6 — Use it in your browser

1. Open **<http://127.0.0.1:5000>**.
2. Type a repository, for example `pallets/flask`, or paste `https://github.com/pallets/flask`, and click **Check health**.
3. Or click one of the example chips:
   - `pallets/flask` — a healthy project with no beginner labels ("Good, but check the gaps")
   - `zulip/zulip` — a large welcoming project ("Great place to start")
   - `firstcontributions/first-contributions` — a beginner tutorial repository
   - `atom/atom` — archived ("Archived - read-only")
4. Read the verdict and the **Full checklist**, then follow **Your first steps**.
5. Click **Check again (fresh data)** to bypass the 5-minute cache and fetch new data from GitHub.

### Troubleshooting

| Problem | What to try |
| --- | --- |
| `python` is not recognized | On Windows try `py -3`; on macOS/Linux try `python3`. Reinstall Python with "Add python.exe to PATH" checked. |
| `Activate.ps1 cannot be loaded` | Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, or use `.venv\Scripts\python.exe` directly (see Step 2). |
| Port 5000 is already in use | Another program is using port 5000. Stop it, or run `python -m flask --app app run --port 5001` and open <http://127.0.0.1:5001>. |
| "GitHub's request limit was reached" | Wait until the time shown in the message, set a `GITHUB_TOKEN` (see below), or try later. Each new repo costs 5 of the 60 hourly requests. |
| "Repository not found" | Check the spelling and make sure the repository is **public**. Private repositories are not supported. |
| A big project says "Couldn't check..." | GitHub did not return the complete file list (the repository is very large). Those checks show a warning rather than failing the project. |

## What the checks are

Each check returns **pass**, **warn**, or **fail** with a plain-English message. Checks only read the facts collected from GitHub; they never make extra network calls.

### Alive & Active — 25% of the total score

| Check | Weight | Pass | Warning | Needs work |
| --- | --- | --- | --- | --- |
| Not archived | 4 | Repository is not archived | — | Repository is archived (read-only) |
| Recent activity (last push) | 5 | Pushed within the last 90 days | 91–365 days ago | More than 365 days ago, or no date |
| Recent commits | 5 | 5 or more commits in the last 90 days | 1–4 commits | 0 commits |
| Issue activity | 4 | An open issue was updated in the last 90 days | No open issues, or none updated recently | — |

### Docs & Setup — 35% of the total score

| Check | Weight | Pass | Warning | Needs work |
| --- | --- | --- | --- | --- |
| README | 7 | README exists and has at least 300 characters | README is shorter than 300 characters | No README |
| Setup instructions | 6 | README mentions setup words such as install, setup, getting started, quick start, usage, how to run, pip install, npm install, docker, or build | README exists but none of those words appear | No README |
| License | 5 | GitHub detects a license | — | No license detected |
| Dependency file | 5 | A manifest such as `requirements.txt`, `pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`, `Gemfile`, etc. is in the repo | File list was incomplete, so it couldn't be checked | No manifest found |
| Tests | 5 | A test file (`test_*.py`, `*.test.js`, `*_spec.rb`, …) or anything inside a `tests/`, `test/`, `spec/`, or `__tests__/` folder | File list was incomplete, so it couldn't be checked | No tests spotted |

### Beginner-Friendly — 40% of the total score

| Check | Weight | Pass | Warning | Needs work |
| --- | --- | --- | --- | --- |
| Starter issues | 12 | At least one open issue has a beginner label (`good first issue`, `good first bug`, `first-timers-only`, `beginner friendly`, `starter issue`, …) | — | No such open issue among the latest 100 |
| Help wanted issues | 5 | At least one open issue has a `help wanted` style label | None found | — |
| Issue templates | 4 | `.github/ISSUE_TEMPLATE/...` or `ISSUE_TEMPLATE.md` exists | Missing, or file list incomplete | — |
| Pull request template | 3 | `pull_request_template.md` or `.github/pull_request_template/...` exists | Missing, or file list incomplete | — |
| Contributing guide | 5 | `CONTRIBUTING.md` (or `.rst` / `.txt` / `.html`) exists | README mentions "contributing" but there is no file; or file list incomplete | No contributing guide |
| Code of conduct | 3 | `CODE_OF_CONDUCT.md` (or similar) exists | Missing, or file list incomplete | — |
| Project description | 3 | Repository description is not empty | Description is empty | — |

**Notes on the rules:**

- Label matching is forgiving: `Good-First-Issue`, `good first issue :)`, and `first-timers-only` all count.
- File checks look at file names anywhere in the repository, so `backend/requirements.txt` counts too.
- "Couldn't check" warnings appear when the file list is missing (for example an empty repository) or truncated (very large repositories). A warning gives half credit instead of punishing the project for missing data.
- The README setup check is a **keyword heuristic**, not language understanding. The app labels it as a guess ("likely explains…").

## How the score and verdict work

1. Every check earns credit for its weight: **pass = 1.0**, **warning = 0.5**, **needs work = 0**.
2. Each area gets a score from 0 to 100: `earned weight ÷ possible weight × 100`, rounded.
3. The overall score is the weighted average of the three area scores (rounded):
   `0.25 × Alive & Active + 0.35 × Docs & Setup + 0.40 × Beginner-Friendly`.
4. The verdict comes from the overall score, with two special rules:

| Condition | Verdict |
| --- | --- |
| Repository is archived | **Archived - read-only** (overrides everything) |
| Score 80–100 **and** at least one starter issue exists (`good first issue` style or `help wanted`) | **Great place to start** |
| Score 80–100 **but** no starter issues exist | **Good, but check the gaps** — it is a solid project, but calling it "great for a first contribution" without any beginner-labeled issue would be misleading |
| Score 60–79 | **Good, but check the gaps** |
| Score 40–59 | **A bit risky for a first contribution** |
| Score 0–39 | **Not beginner-friendly right now** |

Why rules instead of machine learning? The result is **deterministic, explainable, and testable offline**. Every point can be traced to one line in the checklist, and the same facts always produce the same score. The challenge brief says the tool does not need to use AI, so the scoring itself is deliberately simple.

## Where "Your first steps" comes from

The report builds a short action plan from the same facts:

1. **Understand the project** — links to the README (or suggests asking the maintainers if there is none).
2. **Read how to contribute** — links to the CONTRIBUTING file, or explains what to do if there is none.
3. **Set up the project on your computer** — links to the dependency file and mentions running the tests.
4. **Pick a starter issue** — lists up to 5 open `good first issue`-style issues. If there are none, it lists up to 5 `help wanted` issues instead; if there are none of those either, it suggests opening a friendly issue asking where a beginner can help.

For an archived repository, the plan is a single step explaining that archived repositories are read-only.

## API

The dashboard is just a client of one JSON endpoint.

### `GET /api/analyze`

| Query parameter | Required | Meaning |
| --- | --- | --- |
| `repo` | Yes | GitHub link or `owner/repo` text (the same forgiving formats as the search box) |
| `refresh` | No | `1`, `true`, or `yes` skips the 5-minute cache and fetches fresh facts from GitHub |

Example: <http://127.0.0.1:5000/api/analyze?repo=pallets/flask>

The response is a JSON object shaped like this (shortened):

```json
{
  "repo": {
    "full_name": "pallets/flask",
    "html_url": "https://github.com/pallets/flask",
    "description": "The Python micro framework for building web applications.",
    "archived": false,
    "stargazers_count": 73835,
    "forks_count": 17389,
    "language": "Python",
    "license": "BSD-3-Clause",
    "pushed_at": "2026-10-30T...",
    "default_branch": "main"
  },
  "fetched_at": "2026-12-29T09:21:00Z",
  "overall": 82,
  "verdict": {
    "label": "Good, but check the gaps",
    "tone": "ok",
    "summary": "This looks like a solid project, but no open issues are labeled for beginners. ..."
  },
  "categories": [
    { "id": "activity", "label": "Alive & Active", "weight": 25, "score": 100, "passed": 4, "total": 4 }
  ],
  "checks": [
    {
      "id": "recent_push",
      "category": "activity",
      "weight": 5,
      "title": "Recent activity",
      "status": "pass",
      "message": "Last push was 59 days ago. The project looks active.",
      "advice": null
    }
  ],
  "first_steps": [
    {
      "title": "1. Understand the project",
      "detail": "Read the README to learn what the project does and whether it interests you.",
      "links": [{ "label": "Open README.md", "url": "https://github.com/pallets/flask/blob/main/README.md" }]
    }
  ]
}
```

`verdict.tone` is one of `good`, `ok`, `warn`, or `bad` and controls the colors in the UI.

### Errors

Errors come back as `{"error": "a friendly sentence"}` with an HTTP status code:

| Status | When | Example message |
| --- | --- | --- |
| `400` | The input is not a GitHub repository link | "That doesn't look like a GitHub repository link. It should look like https://github.com/owner/repo" |
| `404` | Repository does not exist, is private, or was deleted | "Repository not found. Check the link, or it may be private or deleted." |
| `429` | GitHub's request limit was reached | "GitHub's request limit was reached. Try again at 14:05." |
| `502` | GitHub could not be reached or refused the request | "Couldn't reach GitHub. Please try again in a moment." |
| `500` | An unexpected bug on our side | "Something went wrong on our side. Please try again in a moment." (real details go only to the server log) |

API responses also send `Cache-Control: no-store`, so the browser never shows a stale report; the in-memory collector cache is the one source of truth.

## Rate limits and the optional GitHub token

Without a token, GitHub allows **60 requests per hour per IP address**. Collecting one new repository takes **5 requests** (metadata, README, file tree, up to 100 open issues, up to 100 recent commits). That is about **12 fresh repositories per hour**.

- Checking the same repository again within **5 minutes** uses the in-memory cache and costs **0** requests.
- "Check again (fresh data)" specifically asks for fresh facts and costs 5 requests.
- Restarting the server clears the cache.

To raise the limit to **5,000 requests per hour**, create a GitHub token (a classic token with no extra scopes, or a fine-grained token with public read-only access is enough for public repositories) and set it as an environment variable **for the terminal session** before starting the app.

**Windows (PowerShell):**

```powershell
$env:GITHUB_TOKEN = "your_token_here"
python app.py
```

**macOS / Linux:**

```bash
export GITHUB_TOKEN="your_token_here"
python app.py
```

Keep tokens private: never paste them into chats, commit them, or put them in the README. The variable is read from the environment; no `.env` file is needed. (`.env` is listed in `.gitignore` as an extra safety net.)

## Project structure

```text
sosc-challenge-2/
├── app.py                    Flask app: page route and /api/analyze
├── healthcheck/
│   ├── __init__.py
│   ├── github_client.py      GitHub REST calls, link parsing, friendly errors
│   ├── collector.py          5 API calls, normalized facts, 5-minute cache
│   ├── checks.py             16 rule-based checks in 3 categories
│   └── scoring.py            scores, verdicts, first steps, final report
├── templates/
│   └── index.html            dashboard markup
├── static/
│   ├── style.css             responsive styles
│   ├── app.js                calls the API and renders the report safely
│   └── favicon.svg
├── tests/                    offline pytest suite
├── docs/                     README screenshots
├── requirements.txt
├── .gitignore
└── README.md
```

The request flow:

```text
Browser (static/app.js)
   │  GET /api/analyze?repo=...
   ▼
app.py (Flask route) ──► parse input ──► collector.collect_facts ──► scoring.build_report ──► JSON
                                              │                         │
                                    github_client.py           checks.run_checks
                                   (5 GitHub API calls)        (16 checks + weights)
```

A few design choices worth knowing:

- **The collector, checks, and scoring never import Flask.** They are plain Python functions that can be tested without a browser or a server.
- **The frontend never uses `innerHTML`.** Everything that comes from GitHub (descriptions, issue titles, check messages) is inserted with `textContent`, and links are only rendered if they are `http(s)`. A hostile repo name or issue title is shown as harmless text.
- **Old requests are cancelled** with `AbortController` when a new search starts, so a slow earlier answer cannot overwrite a newer report.
- **The date "days ago" calculations use the collection time** stored in the facts, not the current clock, so results are reproducible and easy to test.

## Tests

```bash
python -m pytest -q
```

The suite is fast, offline, and uses fake GitHub clients/sessions — no network, no API keys needed. Run one file while working on it:

```bash
python -m pytest tests/test_checks.py -q
```

What is covered (148 tests at the time of writing):

- **`tests/test_github_client.py`** — link parsing (URLs, clone URLs, extra paths, invalid input), HTTP error mapping, the optional token header, readme/tree/issues/commits endpoints, rate-limit messages.
- **`tests/test_collector.py`** — the 5-call collection, normalized facts, empty repositories, cache hits, TTL expiry, deep-copy safety.
- **`tests/test_checks.py`** — all 16 checks and their thresholds, label variants, incomplete/truncated file trees, archived and empty repositories.
- **`tests/test_scoring.py`** — weight math, verdict thresholds, the "no starter issues" cap, archived override, first-step links and URL encoding.
- **`tests/test_app.py`** — page markup, `?repo=` prefill escaping, `/api/analyze` success and `400/404/429/502/500` errors, cache refresh flag, `no-store` header.

During development, the dashboard was also checked in a real headless Chrome browser (desktop and 390px mobile layouts, chip clicks, refresh, URL sync, error states) and with a deliberately hostile fake report to confirm nothing injected into the page could execute.

## Limitations and honest notes

- **Public repositories only.** Private repositories, GitHub Enterprise, GitLab, and Bitbucket are not supported.
- **The first page of data is used.** Up to 100 open issues (most recently updated first), up to 100 commits from the last 90 days, and the repository's default branch file tree. A repo with hundreds of open issues may have a starter issue that is not in the first 100.
- **Very large repositories may have a truncated file tree.** In that case file-based checks say "couldn't check" (a warning) instead of failing.
- **Some checks are heuristics.** The README setup check looks for keywords; label checks match common label names. A project using unusual labels or phrasing may be under-counted. Treat the checklist as a guide, not a judgement of the maintainers.
- **Fixed windows.** "Recent" means within 90 days and "stale" means older than 365 days; these are constants at the top of `healthcheck/checks.py`.
- **In-memory cache and development server.** Results reset when the server restarts, and Flask's built-in server is meant for local use, not for large public traffic. A public deployment would need a real WSGI server, a shared cache, and probably a GitHub token of its own.
- **Not a security, license, or code-quality audit.** The license check only asks "did GitHub detect one?", and tests are detected by file names.
- **GitHub data can be slightly out of date** because of GitHub's own caching.

## How AI was used

This project was built in an AI-assisted pair-programming session using **DeepSeek V4.1 Flash** (an open-weights model by DeepSeek, available on Hugging Face) through OpenCode. Every step was explained, run, and tested locally; the AI made mistakes that were caught by tests and live runs and then fixed.

- **`AI-LOG.md`** — personal notes written by me **without AI** (including what worked, what did not, and my own decisions).
- **`ai-session.md`** — an exported copy of the AI session, with personal details and any secrets redacted.

The scoring itself is rule-based and does not call an AI model at runtime.
