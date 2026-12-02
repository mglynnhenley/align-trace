"use strict";
/* Task mining, per task idea: how far it has got (guess → backed by a source → reviewed by an expert → validated),
   which of its claims a fact supports, its open questions, and expert reviews against the fixed checklist.
   The stage is computed by the server from links and reviews; this file only shows it.
   Relies on core.js, runs.js and questions.js (for question labels). */

const candidateChecks = (() => {
  const stages = [["exploratory", "Guess"], ["sourced", "Backed by a source"], ["expert_reviewed", "Reviewed by an expert"], ["validated", "Validated"]];
  const stageNames = Object.fromEntries(stages);
  const supportNames = { supported: "Supported", qualified: "Qualified", unsupported: "Not yet supported" };
  const verdictNames = { realistic: "Realistic", needs_change: "Needs changes", not_realistic: "Not realistic" };
  const claimsCache = new Map();    // candidate id -> {revision, claims, stage}
  const reviewsCache = new Map();   // candidate id -> reviews
  const factsCache = new Map();     // environment id -> Map(fact id -> fact)
  const openPanels = new Set();
  let checklist = null;

  const encoded = id => encodeURIComponent(id);

  async function claimsOf(candidate) {
    const cached = claimsCache.get(candidate.id);
    if (cached && cached.revision === candidate.revision) return cached;
    const result = await api(`/api/task-candidates/${encoded(candidate.id)}/claims`);
    claimsCache.set(candidate.id, result);
    return result;
  }

  async function reviewsOf(candidate) {
    if (!reviewsCache.has(candidate.id)) {
      const result = await api(`/api/task-candidates/${encoded(candidate.id)}/reviews`);
      reviewsCache.set(candidate.id, result.reviews);
      checklist = checklist || result.checklist;
    }
    return reviewsCache.get(candidate.id);
  }

  async function factsOf(environmentId) {
    if (!factsCache.has(environmentId)) {
      const result = await api(`/api/environments/${encoded(environmentId)}/knowledge`);
      factsCache.set(environmentId, new Map(result.findings.map(finding => [finding.id, finding])));
    }
    return factsCache.get(environmentId);
  }

  async function checklistItems() {
    checklist = checklist || (await api("/api/validation-checklist")).checklist;
    return checklist;
  }

  // The server explains the stage in words; show its verdict keys as the names used on this page.
  const readableReason = reason => reason.replace(/\b(not_realistic|needs_change|realistic)\b/g, key => verdictNames[key].toLowerCase());

  function stageBadge(stage) {
    return node("span", { class: "stage-badges" },
      node("span", { class: "stage-badge stage-" + stage.stage, title: stage.reasons.map(readableReason).join(" ") }, stageNames[stage.stage] || stage.stage),
      stage.needs_revision && node("span", { class: "stage-badge stage-revision", title: stage.reasons.map(readableReason).join(" ") }, "Needs revision"));
  }

  function stageLadder(stage) {
    const reached = stages.findIndex(([key]) => key === stage.stage);
    return node("div", { class: "stage-view" },
      node("ol", { class: "stage-ladder", "aria-label": "Stage" }, stages.map(([key, label], index) =>
        node("li", { class: index < reached ? "done" : index === reached ? "current" : "", "aria-current": index === reached ? "step" : null }, label))),
      stage.needs_revision && node("p", { class: "run-warning" }, "Needs revision."),
      node("ul", { class: "stage-reasons" }, stage.reasons.map(reason => node("li", {}, readableReason(reason)))));
  }

  function linkedFacts(citations, facts) {
    const cited = [...citations.supporting.map(id => [id, "Supports"]), ...citations.qualifying.map(id => [id, "Qualifies"])];
    if (!cited.length) return null;
    return node("ul", { class: "reference-list" }, cited.map(([id, role]) => {
      const fact = facts.get(id);
      return node("li", {}, node("span", { class: "tag" }, role), " ",
        fact ? [fact.statement, fact.review === "dismissed" && node("span", { class: "muted" }, " (dismissed)")] : id);
    }));
  }

  function claimView(claim, facts) {
    return node("li", { class: "claim claim-" + claim.support },
      node("div", { class: "finding-head" },
        node("strong", {}, questionLabels.claim[claim.claim] || claim.claim),
        claim.load_bearing && node("span", { class: "flag flag-load-bearing", title: "The task idea falls apart if this is wrong." }, "Load-bearing"),
        node("span", { class: "support-tag support-" + claim.support }, supportNames[claim.support] || claim.support)),
      node("p", { class: "claim-text" }, claim.text),
      linkedFacts(claim.citations, facts));
  }

  function taskQuestions(claims) {
    const seen = new Map();
    for (const claim of claims) for (const question of claim.questions) seen.set(question.id, question);
    return [...seen.values()];
  }

  function questionsView(candidate, claimsResult, rerender) {
    const questions = taskQuestions(claimsResult.claims);
    const create = actionButton("Create questions", async () => {
      const result = await api(`/api/task-candidates/${encoded(candidate.id)}/questions`, "POST", {});
      claimsCache.set(candidate.id, result);
      flash(result.created.length ? `${plural(result.created.length, "question")} created.` : "No new questions: every unsupported claim already has one.");
      rerender();
    });
    return node("section", { class: "check-section" },
      node("h4", {}, "Questions about this task idea"),
      node("p", { class: "muted" }, "One question for each claim no fact supports yet. Answer them on the Environments page under ",
        node("a", { href: `#environments?id=${encoded(candidate.environment_id)}&tab=questions` }, "Open questions"), "."),
      questions.length ? node("ul", { class: "check-questions" }, questions.map(question => node("li", {},
        questionStatusTag(question), " ", questionFlags(question), " ", question.text)))
        : node("p", { class: "empty" }, "No questions yet."),
      create);
  }

  function reviewView(review) {
    const scores = Object.values(review.ratings || {}).map(rating => rating.score);
    const average = scores.length ? (scores.reduce((sum, score) => sum + score, 0) / scores.length).toFixed(1) : "";
    const itemText = key => checklist?.find(item => item.key === key)?.text || key;
    return node("li", { class: "review-item review-" + review.verdict },
      node("div", { class: "finding-head" }, node("span", { class: "verdict-tag verdict-" + review.verdict }, verdictNames[review.verdict] || review.verdict),
        node("strong", {}, review.reviewer),
        node("span", { class: "muted" }, [formatDate(review.created_at), "version " + review.candidate_revision, average && `average score ${average} of 5`].filter(Boolean).join(" · "))),
      review.suggested_changes && node("p", {}, "Suggested changes: ", review.suggested_changes),
      scores.length > 0 && node("details", { class: "context" }, node("summary", {}, "Scores"),
        node("dl", { class: "candidate-fields" }, Object.entries(review.ratings).map(([key, rating]) =>
          [node("dt", {}, itemText(key)), node("dd", {}, `${rating.score} of 5`, rating.reason && ` · ${rating.reason}`)]))));
  }

  function scoreRow(item) {
    const name = "score-" + item.key;
    return node("fieldset", { class: "checklist-item" },
      node("legend", {}, item.text),
      node("div", { class: "score-row" },
        node("span", { class: "score-choices" }, [1, 2, 3, 4, 5].map(score =>
          node("label", { class: "score-choice" }, node("input", { type: "radio", name, value: score }), String(score)))),
        node("input", { name: "reason-" + item.key, maxlength: 1000, placeholder: "Reason", "aria-label": "Reason: " + item.text })));
  }

  function ratingsFrom(form, items) {
    const ratings = {};
    for (const item of items) {
      const score = form.elements["score-" + item.key].value;
      const reason = form.elements["reason-" + item.key].value.trim();
      if (!score && reason) throw new Error("Give a score for every item you wrote a reason for.");
      if (score) ratings[item.key] = { score: Number(score), reason };
    }
    return ratings;
  }

  function reviewForm(candidate, items, onSaved) {
    const error = node("p", { class: "form-error", role: "alert", hidden: true });
    const verdict = (value, label) => node("label", { class: "check-option" }, node("input", { type: "radio", name: "verdict", value, required: true }), label);
    const form = node("form", { class: "stacked-form expert-review-form" },
      node("label", { for: `reviewer-${candidate.id}` }, "Expert's role"),
      node("input", { id: `reviewer-${candidate.id}`, name: "reviewer", maxlength: 300, required: true, placeholder: "Harbour master, UK port authority, 15 years" }),
      node("p", { class: "helper" }, "Score each item from 1 (not at all) to 5 (completely), with a reason. Leave an item blank to skip it."),
      items.map(scoreRow),
      node("fieldset", { class: "choice-group" }, node("legend", {}, "Verdict"),
        Object.entries(verdictNames).map(([value, label]) => verdict(value, label))),
      node("label", { for: `changes-${candidate.id}` }, "Suggested changes", node("span", { class: "optional" }, "Optional")),
      node("textarea", { id: `changes-${candidate.id}`, name: "suggested_changes", rows: 3, maxlength: 5000 }),
      error,
      node("div", { class: "form-footer" }, node("span", { class: "muted" }, `Reviewing version ${candidate.revision}`),
        node("button", { class: "button primary", type: "submit" }, "Save review")));
    form.addEventListener("submit", async event => {
      event.preventDefault(); showError(error, "");
      const submit = $("button[type=submit]", form); submit.disabled = true;
      try {
        await api(`/api/task-candidates/${encoded(candidate.id)}/reviews`, "POST", {
          candidate_revision: candidate.revision, reviewer: form.elements.reviewer.value, ratings: ratingsFrom(form, items),
          verdict: form.elements.verdict.value, suggested_changes: form.elements.suggested_changes.value });
        flash("Review saved.");
        onSaved();
      } catch (failure) { showError(error, failure.message); submit.disabled = false; }
    });
    return form;
  }

  function reviewsView(candidate, reviews, items, onSaved) {
    return node("section", { class: "check-section" },
      node("h4", {}, `Expert reviews (${reviews.length})`),
      node("p", { class: "muted" }, "Before scoring, the expert reads the task cold, without being told which behaviour we are studying. Two reviews of the current text, both realistic, with every load-bearing question settled, make the task idea validated."),
      reviews.length ? node("ul", { class: "review-list" }, reviews.map(reviewView)) : node("p", { class: "empty" }, "No reviews yet."),
      node("details", { class: "context" }, node("summary", {}, "Add an expert review"), reviewForm(candidate, items, onSaved)));
  }

  function forget(candidate) {
    claimsCache.delete(candidate.id);
    reviewsCache.delete(candidate.id);
  }

  /* Returns the stage badge for the card heading and the expandable checks panel; both update in place. */
  function view(candidate) {
    const badge = node("span", { class: "stage-slot" });
    const body = node("div", { class: "check-body" }, node("p", { class: "muted" }, "Loading…"));
    const panel = node("details", { class: "candidate-more candidate-checks", open: openPanels.has(candidate.id) || null },
      node("summary", {}, "Evidence check and expert reviews"), body);

    const showStage = result => badge.replaceChildren(stageBadge(result.stage));
    const reload = async () => { forget(candidate); await fill(); };

    async function fill() {
      try {
        const [claimsResult, reviews, facts, items] = await Promise.all([claimsOf(candidate), reviewsOf(candidate), factsOf(candidate.environment_id), checklistItems()]);
        showStage(claimsResult);
        body.replaceChildren(
          stageLadder(claimsResult.stage),
          node("section", { class: "check-section" }, node("h4", {}, "Claims"),
            node("p", { class: "muted" }, "What the task idea assumes about the place, and whether a fact in What we know backs it."),
            node("ul", { class: "claim-list" }, claimsResult.claims.map(claim => claimView(claim, facts)))),
          questionsView(candidate, claimsResult, () => fill()),
          reviewsView(candidate, reviews, items, reload));
      } catch (failure) { body.replaceChildren(node("p", { class: "empty", role: "alert" }, failure.message)); }
    }

    let filled = false;
    const fillOnce = () => { if (!filled) { filled = true; fill(); } };
    claimsOf(candidate).then(showStage).catch(() => badge.replaceChildren());
    if (panel.open) fillOnce();
    panel.addEventListener("toggle", () => {
      if (panel.open) { openPanels.add(candidate.id); fillOnce(); } else openPanels.delete(candidate.id);
    });
    return { badge, panel };
  }

  // Facts may change between visits to the page; drop the cached copies when task mining reloads.
  function reset() {
    factsCache.clear();
    reviewsCache.clear();
    claimsCache.clear();
  }

  return { view, reset };
})();
