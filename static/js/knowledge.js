"use strict";
/* The environment's knowledge base: one growing notebook of facts, and the questions not yet answered.
   This file holds the shared labels, the store the Environments tabs read from, fact cards and the "What we know" tab.
   Relies on core.js and runs.js. */

const factLabels = {
  review: { unreviewed: "Not reviewed yet", accepted: "Accepted", dismissed: "Dismissed" },
  basis: { published: "Published", observed: "Seen it happen", procedure: "Written procedure", hearsay: "Heard of it", opinion: "Opinion" },
  scope: { this: "this organisation", comparable: "a comparable organisation" },
  source: { web: "Website", interview: "Interview", document: "Document", mining: "Task mining research" },
  kind: { workflow: "Workflow", actor: "People", system: "System", permission: "Permission", constraint: "Rule or limit",
    incentive: "Incentive", oversight: "Oversight", other: "Other" },
};

/* Facts, questions and task ideas of the environment being viewed. Tabs read from it and write changes back. */
const knowledgeBase = {
  environmentId: "",
  findings: [],
  questions: [],
  candidates: [],

  async load(environmentId) {
    const encoded = encodeURIComponent(environmentId);
    const [knowledge, candidates] = await Promise.all([
      api(`/api/environments/${encoded}/knowledge`), api("/api/task-candidates?environment_id=" + encoded)]);
    Object.assign(this, { environmentId, findings: knowledge.findings, questions: knowledge.questions, candidates: candidates.candidates });
  },

  async reloadQuestions() {
    const result = await api(`/api/environments/${encodeURIComponent(this.environmentId)}/questions`);
    this.questions = result.questions;
  },

  finding(id) { return this.findings.find(finding => finding.id === id); },
  question(id) { return this.questions.find(question => question.id === id); },
  candidate(id) { return this.candidates.find(candidate => candidate.id === id); },

  // The fact a research run's account cites, by knowledge-base ID or by the run's own finding ID.
  findingForRunReference(runId, reference) {
    return this.finding(reference)
      || this.findings.find(finding => finding.provenance.some(entry => entry.id === runId && entry.local_id === reference));
  },

  replaceFinding(updated) {
    this.findings = this.findings.map(finding => finding.id === updated.id ? { ...finding, ...updated } : finding);
  },

  replaceQuestion(updated) {
    const known = this.questions.some(question => question.id === updated.id);
    this.questions = known ? this.questions.map(question => question.id === updated.id ? updated : question) : [...this.questions, updated];
  },
};

// Where a fact came from: its source type, plus "mining" when task-mining research found it.
function factSources(finding) {
  const sources = [finding.source_type];
  if (finding.provenance.some(entry => entry.origin === "mining_run")) sources.push("mining");
  return sources;
}

function foundByText(finding) {
  const runs = new Set(finding.provenance.filter(entry => entry.origin !== "interview").map(entry => entry.id));
  const interviews = new Set(finding.provenance.filter(entry => entry.origin === "interview").map(entry => entry.id));
  return [runs.size && "Found by " + plural(runs.size, "research run"), interviews.size && "From " + plural(interviews.size, "interview")]
    .filter(Boolean).join(" · ");
}

function organisationText(finding) {
  const scope = factLabels.scope[finding.organisation_scope];
  if (finding.organisation && scope) return `${finding.organisation} (${scope})`;
  return finding.organisation || (scope ? scope[0].toUpperCase() + scope.slice(1) : "");
}

function interviewCitation(finding) {
  const time = finding.source_ref.split("#t=")[1];
  return node("cite", {}, "Interview with ", finding.attribution || "an expert", time && ` · at ${time}`);
}

function factCitation(finding) {
  return finding.source_type === "interview" ? interviewCitation(finding) : sourceCitation({ url: finding.source_ref, title: finding.title });
}

function factQuote(finding) {
  return node("blockquote", { class: "fact-quote" }, finding.quote, factCitation(finding));
}

function factReviewActions(finding, onReviewed) {
  const review = value => async () => {
    knowledgeBase.replaceFinding(await api("/api/knowledge/findings/" + encodeURIComponent(finding.id), "PATCH", { review: value }));
    onReviewed();
  };
  return finding.review === "unreviewed"
    ? [actionButton("Accept", review("accepted")), actionButton("Dismiss", review("dismissed"))]
    : [actionButton("Undo", review("unreviewed"))];
}

// Web research reads the organisation and date off the page; code cannot check them, so say who reported them.
function sourceDetailsText(finding) {
  const details = [organisationText(finding), finding.source_date && "dated " + finding.source_date].filter(Boolean).join(", ");
  return details && finding.source_type === "web" ? details + " (reported by the model)" : details;
}

// Facts whose details are open, so a review click or a re-render keeps them open.
const openFacts = new Set();

/* One fact: where it came from, how solid it is and its review state, the statement in one line, and review controls.
   The exact quote, its source and the rest sit behind "Show details". */
function factCard(finding, onReviewed, { open = false } = {}) {
  if (open) openFacts.add(finding.id);
  const details = [sourceDetailsText(finding), foundByText(finding),
    finding.available === false && "Not used for task mining (its research runs are switched off)"].filter(Boolean);
  return node("article", { class: "finding fact review-" + finding.review, id: "fact-" + finding.id },
    node("div", { class: "finding-head" },
      factSources(finding).map(source => node("span", { class: "tag source-tag" }, factLabels.source[source] || source)),
      node("span", { class: "basis-tag basis-" + finding.basis }, factLabels.basis[finding.basis] || finding.basis),
      node("span", { class: "finding-review" }, factLabels.review[finding.review])),
    node("div", { class: "fact-statement" }, summaryWithDetails(finding.statement, [
      factQuote(finding),
      node("p", { class: "fact-meta" }, [factLabels.kind[finding.kind] || finding.kind, ...details].join(" · "), " · ",
        node("span", { class: "mono fact-id" }, finding.id))],
    { open: openFacts.has(finding.id), onToggle: isOpen => isOpen ? openFacts.add(finding.id) : openFacts.delete(finding.id) })),
    node("div", { class: "finding-actions" }, factReviewActions(finding, onReviewed)));
}

/* The "What we know" tab: every fact in the notebook, filterable by source and review state. */
const factsTab = (() => {
  const sourceChoices = [["", "All sources"], ["web", "Websites"], ["mining", "Task mining research"], ["interview", "Interviews"], ["document", "Documents"]];
  const reviewChoices = [["", "Any review state"], ["unreviewed", "Not reviewed yet"], ["accepted", "Accepted"], ["dismissed", "Dismissed"]];
  const collapsedSize = 10;
  const filters = { source: "", review: "" };

  const matches = finding => (!filters.source || factSources(finding).includes(filters.source))
    && (!filters.review || finding.review === filters.review);

  function filterControl(label, choices, key, rerender) {
    const control = selectControl(choices, filters[key], { "aria-label": label });
    control.addEventListener("change", () => { filters[key] = control.value; rerender(); });
    return node("label", { class: "inline-filter" }, label, control);
  }

  function summary(findings) {
    const count = state => findings.filter(finding => finding.review === state).length;
    return `${plural(findings.length, "fact")} · ${count("accepted")} accepted · ${count("unreviewed")} not reviewed yet · ${count("dismissed")} dismissed`;
  }

  function factList(shown, focusId, rerender) {
    const list = node("div", { class: "fact-list" });
    const card = finding => factCard(finding, rerender, { open: finding.id === focusId });
    if (focusId) list.append(...shown.map(card));
    else appendCollapsed(list, shown, card, collapsedSize);
    if (!shown.length) list.append(node("p", { class: "empty" }, knowledgeBase.findings.length ? "No facts match these filters." : "No facts yet. Research the environment or add an interview."));
    return list;
  }

  function highlight(focusId) {
    const target = document.getElementById("fact-" + focusId);
    if (!target) return;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.classList.add("highlight");
    setTimeout(() => target.classList.remove("highlight"), 1600);
  }

  // With focusId, filters are cleared and the whole list shown so the fact can be scrolled to.
  function render(container, context, focusId = "") {
    if (focusId) Object.assign(filters, { source: "", review: "" });
    const findings = knowledgeBase.findings;
    setContent(container,
      node("p", { class: "muted section-intro", title: "Dismissed facts are not used for task ideas." }, "Facts from research and interviews. Dismiss any that are wrong."),
      node("div", { class: "filter-bar" },
        filterControl("Source", sourceChoices, "source", context.rerender),
        filterControl("Review", reviewChoices, "review", context.rerender),
        node("span", { class: "muted", role: "status" }, summary(findings))),
      factList(findings.filter(matches), focusId, context.rerender));
    if (focusId) requestAnimationFrame(() => highlight(focusId));
  }

  return { render };
})();
