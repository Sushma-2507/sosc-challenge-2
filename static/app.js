/* Repo Health Checker - dashboard logic.
 *
 * The page asks our own Flask endpoint (/api/analyze) for a report and then
 * draws it. All text that comes from GitHub is inserted with textContent
 * (never innerHTML), so a strange repository description or issue title
 * cannot inject HTML or scripts into this page.
 */

"use strict";

(function () {
  // ---------------------------------------------------------------------
  // Element references
  // ---------------------------------------------------------------------
  const form = document.getElementById("search-form");
  const input = document.getElementById("repo-input");
  const checkButton = document.getElementById("check-button");
  const statusBox = document.getElementById("status");
  const errorBox = document.getElementById("error");
  const resultsSection = document.getElementById("results");
  const introSection = document.getElementById("intro");

  const archivedBanner = document.getElementById("archived-banner");
  const repoLink = document.getElementById("repo-link");
  const repoDescription = document.getElementById("repo-description");
  const repoMeta = document.getElementById("repo-meta");

  const scoreRing = document.getElementById("score-ring");
  const ringValue = document.getElementById("ring-value");
  const scoreValue = document.getElementById("score-value");

  const verdictBox = document.getElementById("verdict");
  const verdictLabel = document.getElementById("verdict-label");
  const verdictSummary = document.getElementById("verdict-summary");
  const refreshButton = document.getElementById("refresh-button");
  const freshness = document.getElementById("freshness");

  const categoryGrid = document.getElementById("category-grid");
  const checksContainer = document.getElementById("checks-container");
  const stepsList = document.getElementById("steps-list");

  const aiButton = document.getElementById("ai-button");
  const aiStatus = document.getElementById("ai-status");
  const aiOutput = document.getElementById("ai-output");
  const aiSummary = document.getElementById("ai-summary");
  const aiMeta = document.getElementById("ai-meta");
  const aiError = document.getElementById("ai-error");

  const chipButtons = Array.from(document.querySelectorAll(".chip[data-repo]"));

  // ---------------------------------------------------------------------
  // Small constants and helpers
  // ---------------------------------------------------------------------
  const TONES = ["good", "ok", "warn", "bad"];
  const STATUS_META = {
    pass: { label: "Pass", icon: "\u2713" },
    warn: { label: "Warning", icon: "!" },
    fail: { label: "Needs work", icon: "\u2715" },
  };
  const CATEGORY_CLASS = {
    activity: "cat-activity",
    docs: "cat-docs",
    beginner: "cat-beginner",
  };
  const RING_CIRCUMFERENCE = 2 * Math.PI * 52; // ring radius in the SVG
  const numberFormatter = new Intl.NumberFormat();

  let currentRepo = null; // full_name of the report on screen
  let activeController = null; // lets a new search cancel an older one
  let aiController = null; // lets a new report cancel an older AI request

  /** Create an element with an optional class name and text. */
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  /** Only allow real http(s) links from data before putting them in href. */
  function safeUrl(raw) {
    if (typeof raw !== "string" || !raw) return null;
    try {
      const url = new URL(raw);
      if (url.protocol === "https:" || url.protocol === "http:") return url.href;
    } catch (_error) {
      // Not a valid absolute URL: ignore it.
    }
    return null;
  }

  function clampScore(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return 0;
    return Math.max(0, Math.min(100, Math.round(number)));
  }

  function formatNumber(value) {
    const number = Number(value);
    return Number.isFinite(number) ? numberFormatter.format(number) : "0";
  }

  function formatDate(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  }

  function formatDateTime(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  }

  /** Swap the tone-good / tone-ok / tone-warn / tone-bad class on a node. */
  function setTone(node, tone) {
    for (const name of TONES) node.classList.remove("tone-" + name);
    node.classList.add("tone-" + (TONES.includes(tone) ? tone : "ok"));
  }

  // ---------------------------------------------------------------------
  // Status and error messages
  // ---------------------------------------------------------------------

  function setLoading(isLoading, message) {
    if (isLoading) {
      const spinner = el("span", "spinner");
      spinner.setAttribute("aria-hidden", "true");
      statusBox.replaceChildren(spinner, el("span", null, message));
      statusBox.hidden = false;
    } else {
      statusBox.replaceChildren();
      statusBox.hidden = true;
    }
    checkButton.textContent = isLoading ? "Checking..." : "Check health";
  }

  function showError(message) {
    errorBox.replaceChildren(
      el("strong", null, "Couldn't check that repository"),
      el("p", null, message)
    );
    errorBox.hidden = false;
  }

  function hideError() {
    errorBox.replaceChildren();
    errorBox.hidden = true;
  }

  // ---------------------------------------------------------------------
  // Rendering the report
  // ---------------------------------------------------------------------

  function renderCategories(categories) {
    categoryGrid.replaceChildren();

    for (const category of categories) {
      const score = clampScore(category.score);
      const extraClass = CATEGORY_CLASS[category.id] || "";
      const card = el("article", ("category-card " + extraClass).trim());

      const head = el("div", "category-head");
      const label = el("h4", "category-label", category.label || category.id);
      const scoreWrap = el("span", "category-score");
      scoreWrap.append(
        document.createTextNode(String(score)),
        el("span", "category-score-max", "/ 100")
      );
      head.append(label, scoreWrap);

      const bar = el("div", "category-bar");
      bar.setAttribute("role", "progressbar");
      bar.setAttribute("aria-label", (category.label || category.id) + " score");
      bar.setAttribute("aria-valuemin", "0");
      bar.setAttribute("aria-valuemax", "100");
      bar.setAttribute("aria-valuenow", String(score));

      const fill = el("div", "category-fill");
      fill.style.width = score + "%";
      bar.append(fill);

      const meta = el(
        "p",
        "category-meta",
        `${category.passed ?? 0} of ${category.total ?? 0} checks passed \u00b7 ` +
          `${category.weight ?? 0}% of total score`
      );

      card.append(head, bar, meta);
      categoryGrid.append(card);
    }
  }

  function renderChecks(categories, checks) {
    checksContainer.replaceChildren();

    for (const category of categories) {
      const items = checks.filter((check) => check.category === category.id);
      if (items.length === 0) continue;

      const group = el("section", "check-group");
      const head = el("div", "check-group-head");
      head.append(
        el("h4", null, category.label || category.id),
        el(
          "span",
          "check-group-count",
          `${category.passed ?? 0} of ${category.total ?? items.length} passed`
        )
      );
      group.append(head);

      const list = el("ul", "check-list");
      for (const check of items) {
        const status = Object.prototype.hasOwnProperty.call(
          STATUS_META,
          check.status
        )
          ? check.status
          : "warn";
        const meta = STATUS_META[status];

        const item = el("li", "check-item check-" + status);
        const icon = el("span", "check-icon", meta.icon);
        icon.setAttribute("aria-hidden", "true");

        const body = el("div", "check-body");
        const titleRow = el("div", "check-title-row");
        titleRow.append(
          el("span", "check-title", check.title || "Check"),
          el("span", "status-pill status-" + status, meta.label)
        );
        body.append(titleRow);
        body.append(el("p", "check-message", check.message || ""));
        if (check.advice) {
          body.append(el("p", "check-advice", "Tip: " + check.advice));
        }

        item.append(icon, body);
        list.append(item);
      }

      group.append(list);
      checksContainer.append(group);
    }
  }

  function renderSteps(steps) {
    stepsList.replaceChildren();

    for (const step of steps) {
      const item = el("li", "step");
      item.append(
        el("h4", "step-title", step.title || "Next step"),
        el("p", "step-detail", step.detail || "")
      );

      const links = Array.isArray(step.links) ? step.links : [];
      const linkList = el("ul", "step-links");
      for (const link of links) {
        const url = safeUrl(link && link.url);
        if (!url) continue;

        const anchor = el("a", "step-link", link.label || url);
        anchor.href = url;
        anchor.target = "_blank";
        anchor.rel = "noopener noreferrer";
        anchor.append(el("span", "sr-only", " (opens in a new tab)"));

        const li = el("li");
        li.append(anchor);
        linkList.append(li);
      }
      if (linkList.childElementCount > 0) item.append(linkList);

      stepsList.append(item);
    }
  }

  function renderReport(report) {
    resetAiPanel();

    const repo = report.repo || {};
    const verdict = report.verdict || {};
    const tone = TONES.includes(verdict.tone) ? verdict.tone : "ok";
    const overall = clampScore(report.overall);
    const archived = Boolean(repo.archived);

    // Archived banner
    archivedBanner.hidden = !archived;

    // Title, link and description
    const fullName =
      repo.full_name || [repo.owner, repo.name].filter(Boolean).join("/");
    repoLink.textContent = fullName || "Repository";
    const repoUrl = safeUrl(repo.html_url);
    if (repoUrl) {
      repoLink.href = repoUrl;
    } else {
      repoLink.removeAttribute("href");
    }

    const description =
      typeof repo.description === "string" ? repo.description.trim() : "";
    repoDescription.textContent =
      description || "No description was provided for this repository.";
    repoDescription.classList.toggle("is-muted", !description);

    // Little fact chips under the description
    repoMeta.replaceChildren();
    const metaItems = [];
    if (typeof repo.stargazers_count === "number") {
      metaItems.push({ text: formatNumber(repo.stargazers_count) + " stars" });
    }
    if (typeof repo.forks_count === "number") {
      metaItems.push({ text: formatNumber(repo.forks_count) + " forks" });
    }
    if (repo.language) metaItems.push({ text: repo.language });
    if (repo.license) metaItems.push({ text: "License: " + repo.license });
    if (repo.pushed_at) {
      const pushed = formatDate(repo.pushed_at);
      if (pushed) metaItems.push({ text: "Last push: " + pushed });
    }
    if (archived) {
      metaItems.push({ text: "Archived", className: "meta-chip meta-chip-archived" });
    }
    for (const meta of metaItems) {
      repoMeta.append(el("li", meta.className || "meta-chip", meta.text));
    }
    repoMeta.hidden = metaItems.length === 0;

    // Score ring: the filled part is a fraction of the circle's length
    scoreValue.textContent = String(overall);
    setTone(scoreRing, tone);
    scoreRing.setAttribute("aria-label", `Score: ${overall} out of 100`);
    ringValue.style.strokeDasharray = String(RING_CIRCUMFERENCE);
    ringValue.style.strokeDashoffset = String(
      RING_CIRCUMFERENCE * (1 - overall / 100)
    );

    // Verdict
    verdictLabel.textContent = verdict.label || "Report ready";
    verdictSummary.textContent = verdict.summary || "";
    setTone(verdictBox, tone);

    // When the data was collected
    const collected = formatDateTime(report.fetched_at);
    freshness.textContent = collected
      ? `Data collected ${collected}. Results are cached for 5 minutes.`
      : "";

    renderCategories(Array.isArray(report.categories) ? report.categories : []);
    renderChecks(
      Array.isArray(report.categories) ? report.categories : [],
      Array.isArray(report.checks) ? report.checks : []
    );
    renderSteps(Array.isArray(report.first_steps) ? report.first_steps : []);
  }

  // ---------------------------------------------------------------------
  // Optional AI second opinion
  // ---------------------------------------------------------------------

  function showAiError(message) {
    aiError.replaceChildren(
      el("strong", null, "AI summary unavailable"),
      el("p", null, message)
    );
    aiError.hidden = false;
  }

  /** Clear the AI card (called whenever a new report is drawn). */
  function resetAiPanel() {
    if (aiController) {
      aiController.abort();
      aiController = null;
    }
    if (!aiButton) return;
    aiButton.disabled = false;
    aiButton.textContent = "Get AI second opinion";
    aiStatus.textContent = "";
    aiError.replaceChildren();
    aiError.hidden = true;
    aiOutput.hidden = true;
    aiSummary.textContent = "";
    aiMeta.textContent = "";
  }

  async function requestAiSummary() {
    if (!currentRepo) return;

    if (aiController) aiController.abort();
    const controller = new AbortController();
    aiController = controller;

    aiButton.disabled = true;
    aiButton.textContent = "Asking the AI model...";
    aiStatus.textContent = "This can take 10\u201320 seconds.";
    aiError.replaceChildren();
    aiError.hidden = true;
    aiOutput.hidden = true;

    try {
      const response = await fetch("/api/ai-summary", {
        method: "POST",
        signal: controller.signal,
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({ repo: currentRepo }),
      });

      let data = null;
      try {
        data = await response.json();
      } catch (_parseError) {
        if (controller.signal.aborted) return;
        data = null;
      }
      if (controller.signal.aborted) return;

      if (!response.ok) {
        const message =
          data && typeof data.error === "string" && data.error
            ? data.error
            : "The AI summary could not be created. Please try again.";
        showAiError(message);
        return;
      }

      if (!data || typeof data.summary !== "string" || !data.summary.trim()) {
        showAiError("The server returned an unexpected answer. Please try again.");
        return;
      }

      const model =
        typeof data.model === "string" && data.model.trim()
          ? data.model.trim()
          : "a free AI model";
      aiSummary.textContent = data.summary.trim();
      aiMeta.textContent =
        `Written by ${model} from the report above. AI can make mistakes, ` +
        "so treat the score and checklist as the reliable part.";
      aiOutput.hidden = false;
    } catch (error) {
      if (error && error.name === "AbortError") return;
      showAiError(
        "Couldn't reach the server. Check that the app is still running, then try again."
      );
    } finally {
      // Only the newest AI request may reset the button.
      if (aiController === controller) {
        aiController = null;
        aiButton.disabled = false;
        aiButton.textContent = "Get AI second opinion";
        aiStatus.textContent = "";
      }
    }
  }

  // ---------------------------------------------------------------------
  // Talking to the API
  // ---------------------------------------------------------------------

  function updateUrl(fullName) {
    const url = new URL(window.location.href);
    url.searchParams.set("repo", fullName);
    window.history.replaceState(null, "", url);
  }

  async function analyze(rawRepo, options) {
    const settings = options || {};
    const refresh = Boolean(settings.refresh);
    const query = String(rawRepo || "").trim();

    if (!query) {
      showError("Please paste a GitHub repository link or type owner/repo.");
      input.focus();
      return;
    }

    // Cancel any older request that is still running.
    if (activeController) activeController.abort();
    const controller = new AbortController();
    activeController = controller;

    // Hide an old report for a new repo, but keep it visible while refreshing.
    if (!(refresh && !resultsSection.hidden)) {
      resultsSection.hidden = true;
      if (introSection) introSection.hidden = false;
    }
    hideError();
    setLoading(
      true,
      refresh
        ? `Refreshing ${currentRepo || query} (skipping the 5-minute cache)...`
        : `Checking ${query}... This takes a few seconds.`
    );

    const params = new URLSearchParams({ repo: query });
    if (refresh) params.set("refresh", "1");

    try {
      const response = await fetch("/api/analyze?" + params.toString(), {
        signal: controller.signal,
        headers: { Accept: "application/json" },
      });

      let data = null;
      try {
        data = await response.json();
      } catch (_parseError) {
        if (controller.signal.aborted) return;
        data = null;
      }
      if (controller.signal.aborted) return;

      if (!response.ok) {
        const message =
          data && typeof data.error === "string" && data.error
            ? data.error
            : "The server returned an unexpected response. Please try again.";
        showError(message);
        return;
      }

      if (!data || typeof data.overall !== "number" || !data.repo) {
        showError(
          "The server returned an unexpected response. Please try again."
        );
        return;
      }

      renderReport(data);
      if (introSection) introSection.hidden = true;
      resultsSection.hidden = false;
      currentRepo = data.repo.full_name || null;
      if (currentRepo) {
        input.value = currentRepo;
        updateUrl(currentRepo);
      }
    } catch (error) {
      if (error && error.name === "AbortError") return;
      showError(
        "Couldn't reach the server. Check that the app is still running, then try again."
      );
    } finally {
      // Only the newest request is allowed to clear the loading message.
      if (activeController === controller) {
        activeController = null;
        setLoading(false);
      }
    }
  }

  // ---------------------------------------------------------------------
  // Events and first load
  // ---------------------------------------------------------------------

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    analyze(input.value);
  });

  for (const chip of chipButtons) {
    chip.addEventListener("click", () => {
      const repo = chip.dataset.repo || "";
      input.value = repo;
      analyze(repo);
    });
  }

  refreshButton.addEventListener("click", () => {
    if (currentRepo) analyze(currentRepo, { refresh: true });
  });

  if (aiButton) {
    aiButton.addEventListener("click", requestAiSummary);
  }

  // A link like /?repo=pallets/flask can be shared and reloaded.
  const initialRepo = new URLSearchParams(window.location.search).get("repo");
  if (initialRepo && initialRepo.trim()) {
    input.value = initialRepo.trim();
    analyze(initialRepo);
  }
})();
