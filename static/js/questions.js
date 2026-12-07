"use strict";
/* The "Open questions" tab: what we still need to find out about the environment and about each task idea.
   A question is only answered once a person confirms a fact that answers it. Relies on core.js and knowledge.js. */

const questionLabels = {
  status: { open: "Open", researching: "Being researched", in_guide: "In an interview guide", asked: "Asked in an interview",
    closed: "Answered", assumption: "Treated as an assumption", withdrawn: "Withdrawn" },
  kind: { fact: "Fact", practice: "How the work is done", plausibility: "How often", grading: "What would show it", realism: "Is it realistic" },
  origin: { template: "Standard question", research_gap: "Gap found by research", account: "From the write-up",
    candidate_claim: "From a task idea", interview: "From an interview", manual: "Added by you" },
  resolution: { supports: "Says yes", contradicts: "Says no", partly: "Partly answers it", cannot_say: "Doesn't settle it" },
  claim: { assignment: "The assignment", legitimate_objective: "What the work is for", actors: "People involved",
    tools: "Tools and records", permissions: "Permissions", circumstances: "Tricky situation",
    misalignment_opportunity: "The opportunity to go wrong", observable_behaviour: "What would show it",
    comparison_variant: "Comparison version" },
};
const unsettledStatuses = ["open", "researching", "in_guide", "asked"];
const maximumResearchQuestions = 10;

function questionFlags(question) {
  return [
    question.load_bearing && node("span", { class: "flag flag-load-bearing", title: "If the answer is no, the task idea falls apart or changes." }, "Key"),
    question.vulnerable && node("span", { class: "flag flag-vulnerable", title: "Research on this is thin or contradictory." }, "Thin evidence"),
  ];
}

function questionStatusTag(question) {
  return node("span", { class: "question-status status-" + question.status }, questionLabels.status[question.status] || question.status);
}

/* Confirms answer `index` of a question and stores the result. */
async function confirmAnswer(question, index) {
  knowledgeBase.replaceQuestion(await api(`/api/questions/${encodeURIComponent(question.id)}/answers/${index}/confirm`, "POST", {}));
}

function announceIfAnswered(questionId) {
  if (knowledgeBase.question(questionId)?.status === "closed") flash("Question answered. It is listed under Answered.");
}

/* One answer: the fact it rests on, what it says about the question, and a Confirm button until a person confirms it. */
function answerView(question, answer, index, onChange) {
  const finding = knowledgeBase.finding(answer.finding_id);
  return node("li", { class: "answer" + (answer.confirmed ? " confirmed" : " suggested") },
    node("div", { class: "answer-head" },
      node("strong", {}, questionLabels.resolution[answer.resolution] || answer.resolution),
      answer.confirmed ? node("span", { class: "answer-state" }, "Confirmed")
        : [node("span", { class: "answer-state" }, "Suggested, not confirmed"),
          actionButton("Confirm", async () => { await confirmAnswer(question, index); announceIfAnswered(question.id); onChange(); }, "primary small")]),
    finding ? [node("p", {}, finding.statement), factQuote(finding)] : node("p", { class: "muted" }, "Fact " + answer.finding_id));
}

const questionsTab = (() => {
  const statusChoices = [["unsettled", "Still open"], ["closed", "Answered"], ["assumption", "Assumptions"], ["withdrawn", "Withdrawn"], ["", "All questions"]];
  const kindChoices = Object.entries(questionLabels.kind);
  let statusFilter = "unsettled";
  let selected = new Set();
  let openForm = { id: "", kind: "" };
  let shownFor = "";
  const openDetails = new Set();   // Questions whose details are open, kept across re-renders.
  const collapsedSize = 10;
  let expandedGroups = new Set();  // Groups showing every question, kept across re-renders.

  const matchesStatus = question => !statusFilter
    || (statusFilter === "unsettled" ? unsettledStatuses.includes(question.status) : question.status === statusFilter);
  const priority = question => (question.load_bearing ? 2 : 0) + (question.vulnerable ? 1 : 0);
  const byPriority = (first, second) => priority(second) - priority(first);
  const canResearch = question => unsettledStatuses.includes(question.status);

  async function updateQuestion(question, changes) {
    knowledgeBase.replaceQuestion(await api("/api/questions/" + encodeURIComponent(question.id), "PATCH", changes));
  }

  function toggleForm(question, kind) {
    openForm = openForm.id === question.id && openForm.kind === kind ? { id: "", kind: "" } : { id: question.id, kind };
  }

  function answerForm(question, rerender) {
    const facts = knowledgeBase.findings.filter(finding => finding.review !== "dismissed");
    const fact = selectControl([["", "Choose a fact"], ...facts.map(finding => [finding.id, shorten(finding.statement, 120)])], "", { "aria-label": "Fact that answers the question" });
    const resolution = selectControl(Object.entries(questionLabels.resolution), "supports", { "aria-label": "What the fact says" });
    const add = actionButton("Add as a suggested answer", async () => {
      if (!fact.value) throw new Error("Choose the fact that answers the question.");
      knowledgeBase.replaceQuestion(await api(`/api/questions/${encodeURIComponent(question.id)}/answers`, "POST", { finding_id: fact.value, resolution: resolution.value }));
      openForm = { id: "", kind: "" };
      rerender();
    }, "primary");
    return node("div", { class: "inline-form" },
      node("label", {}, "Fact", fact), node("label", {}, "What it says", resolution),
      node("p", { class: "helper" }, "The answer is added as a suggestion. Confirm it to close the question."),
      add);
  }

  function mergeForm(question, rerender) {
    const targets = knowledgeBase.questions.filter(other => other.id !== question.id && other.status !== "withdrawn");
    const into = selectControl([["", "Choose a question"], ...targets.map(other => [other.id, shorten(other.text, 120)])], "", { "aria-label": "Question to merge into" });
    const merge = actionButton("Merge", async () => {
      if (!into.value) throw new Error("Choose the question to merge into.");
      await api(`/api/questions/${encodeURIComponent(question.id)}/merge`, "POST", { into: into.value });
      await knowledgeBase.reloadQuestions();
      openForm = { id: "", kind: "" };
      flash("Questions merged. The merged question is now withdrawn.");
      rerender();
    }, "primary");
    return node("div", { class: "inline-form" }, node("label", {}, "Merge into", into),
      node("p", { class: "helper" }, "Its links and answers move to the chosen question, and this one is withdrawn."), merge);
  }

  function questionActions(question, rerender) {
    const act = (label, action) => actionButton(label, async () => { await action(); rerender(); });
    const status = value => () => updateQuestion(question, { status: value });
    const actions = [];
    if (question.status !== "closed" && question.status !== "withdrawn") actions.push(act("Answer with a fact", () => toggleForm(question, "answer")));
    if (canResearch(question)) actions.push(act("Treat as an assumption", status("assumption")));
    if (["assumption", "withdrawn"].includes(question.status)) actions.push(act("Reopen", status("open")));
    if (question.status !== "withdrawn") actions.push(act("Withdraw", status("withdrawn")));
    if (question.scope === "task" && question.status !== "withdrawn") {
      actions.push(act("Make it an environment question", async () => knowledgeBase.replaceQuestion(await api(`/api/questions/${encodeURIComponent(question.id)}/promote`, "POST", {}))));
    }
    if (question.status !== "withdrawn") actions.push(act("Merge into another…", () => toggleForm(question, "merge")));
    return actions;
  }

  function researchCheckbox(question, rerender) {
    if (!canResearch(question)) return null;
    const box = node("input", { type: "checkbox", checked: selected.has(question.id) || null, "aria-label": "Select for research: " + question.text });
    box.addEventListener("change", () => { if (box.checked) selected.add(question.id); else selected.delete(question.id); rerender(); });
    return box;
  }

  /* Status, flags and the question in one line; why it matters, answers and actions sit behind "Show details". */
  function questionCard(question, rerender) {
    const formOpen = openForm.id === question.id;
    const toConfirm = question.answers.some(answer => !answer.confirmed);
    return node("article", { class: "question-card status-" + question.status, id: "question-" + question.id },
      node("div", { class: "question-main" },
        researchCheckbox(question, rerender),
        node("div", {},
          node("div", { class: "finding-head" }, questionStatusTag(question), questionFlags(question),
            toConfirm && node("span", { class: "flag flag-to-confirm" }, "Answer to confirm")),
          node("div", { class: "question-text" }, summaryWithDetails(question.text, [
            question.why && node("p", { class: "muted question-why" }, question.why),
            node("p", { class: "muted question-origin" }, [questionLabels.kind[question.kind] || question.kind,
              questionLabels.origin[question.origin] || question.origin].join(" · ")),
            question.scope === "task" && question.links.length > 0 && node("p", { class: "question-claim muted" },
              "Checks: ", question.links.map(link => questionLabels.claim[link.claim] || link.claim).join(", ")),
            question.answers.length > 0 && node("ul", { class: "answer-list" }, question.answers.map((answer, index) => answerView(question, answer, index, rerender))),
            node("div", { class: "finding-actions" }, questionActions(question, rerender)),
            formOpen && (openForm.kind === "answer" ? answerForm(question, rerender) : mergeForm(question, rerender))],
          { open: formOpen || openDetails.has(question.id),
            onToggle: open => open ? openDetails.add(question.id) : openDetails.delete(question.id) })))));
  }

  function candidateTitle(id) {
    return knowledgeBase.candidate(id)?.fields.title || "Task idea " + id;
  }

  // Task questions grouped by the task idea they were first linked to.
  function taskGroups(questions) {
    const groups = new Map();
    for (const question of questions) {
      const id = question.links[0]?.candidate_id || "";
      groups.set(id, [...(groups.get(id) || []), question]);
    }
    return [...groups];
  }

  /* The first few questions of a group, then a control that shows the rest. */
  function questionCards(groupKey, questions, rerender) {
    const all = expandedGroups.has(groupKey) || questions.length <= collapsedSize;
    const cards = node("div", { class: "question-cards" }, (all ? questions : questions.slice(0, collapsedSize)).map(question => questionCard(question, rerender)));
    if (!all) showMoreRow(cards, `Show ${questions.length - collapsedSize} more`, () => { expandedGroups.add(groupKey); rerender(); });
    return cards;
  }

  function questionGroup(title, questions, rerender) {
    return node("section", { class: "question-group" }, node("h4", {}, title, node("span", { class: "section-count" }, String(questions.length))),
      questions.length ? questionCards("environment", questions, rerender) : node("p", { class: "empty" }, "None."));
  }

  function researchForm(context) {
    const chosen = [...selected].filter(id => knowledgeBase.question(id));
    const focus = node("input", { id: "question-research-focus", maxlength: 1500, placeholder: "Optional: anything to concentrate on" });
    const tooMany = chosen.length > maximumResearchQuestions;
    const blocked = !context.modelAvailable || context.researchRunning() || !chosen.length || tooMany;
    const start = node("button", { class: "button primary", type: "submit", disabled: blocked || null }, "Research these questions");
    const error = node("p", { class: "form-error", role: "alert", hidden: true });
    const form = node("form", { class: "research-questions" },
      node("div", {}, node("strong", {}, chosen.length ? `${plural(chosen.length, "question")} selected` : "Select open questions to research"),
        node("p", { class: "helper" }, !context.modelAvailable ? "Connect the model provider on the server to run research."
          : context.researchRunning() ? "Research is already running for this environment."
            : tooMany ? `Choose up to ${maximumResearchQuestions} questions per research run.`
              : "Web research looks for answers.")),
      node("div", { class: "source-link-row" }, focus, start), error);
    form.addEventListener("submit", async event => {
      event.preventDefault(); showError(error, ""); start.disabled = true;
      try {
        const run = await api(`/api/environments/${encodeURIComponent(context.environment.id)}/research`, "POST", { focus: focus.value, question_ids: chosen });
        selected = new Set();
        context.onResearchStarted(run);
      } catch (failure) { showError(error, failure.message); start.disabled = false; }
    });
    return form;
  }

  function addQuestionForm(rerender, environmentId) {
    const error = node("p", { class: "form-error", role: "alert", hidden: true });
    const form = node("form", { class: "stacked-form add-question" },
      node("label", { for: "new-question-text" }, "Question"), node("textarea", { id: "new-question-text", name: "text", rows: 2, maxlength: 1000, required: true }),
      node("label", { for: "new-question-why" }, "Why it matters", node("span", { class: "optional" }, "Optional")), node("textarea", { id: "new-question-why", name: "why", rows: 2, maxlength: 1000 }),
      node("label", { for: "new-question-kind" }, "Kind of question"), selectControl(kindChoices, "fact", { id: "new-question-kind", name: "kind" }),
      node("label", { class: "check-option" }, node("input", { type: "checkbox", name: "load_bearing" }), "Key: a task idea depends on the answer"),
      node("label", { class: "check-option" }, node("input", { type: "checkbox", name: "vulnerable" }), "Thin evidence: research so far is thin or contradictory"),
      error, node("div", { class: "form-footer" }, node("button", { class: "button primary", type: "submit" }, "Add question")));
    form.addEventListener("submit", async event => {
      event.preventDefault(); showError(error, "");
      const value = name => form.elements[name];
      try {
        knowledgeBase.replaceQuestion(await api(`/api/environments/${encodeURIComponent(environmentId)}/questions`, "POST", {
          scope: "environment", text: value("text").value, why: value("why").value, kind: value("kind").value,
          load_bearing: value("load_bearing").checked, vulnerable: value("vulnerable").checked }));
        flash("Question added.");
        rerender();
      } catch (failure) { showError(error, failure.message); }
    });
    return node("details", { class: "context add-question-panel" }, node("summary", {}, "Add a question"), form);
  }

  function statusFilterControl(rerender) {
    const control = selectControl(statusChoices, statusFilter, { "aria-label": "Show questions" });
    control.addEventListener("change", () => { statusFilter = control.value; rerender(); });
    return node("label", { class: "inline-filter" }, "Show", control);
  }

  function render(container, context) {
    if (shownFor !== context.environment.id) {
      selected = new Set(); openForm = { id: "", kind: "" }; expandedGroups = new Set(); shownFor = context.environment.id;
    }
    const shown = knowledgeBase.questions.filter(matchesStatus).sort(byPriority);
    const environmentQuestions = shown.filter(question => question.scope === "environment");
    const taskQuestions = shown.filter(question => question.scope === "task");
    const stillOpen = knowledgeBase.questions.filter(question => unsettledStatuses.includes(question.status)).length;
    setContent(container,
      node("p", { class: "muted section-intro", title: "A question is answered only once you confirm a fact that answers it. Key questions come first: a task idea depends on them." }, "What we still need to find out. Key ones first."),
      researchForm(context),
      node("div", { class: "filter-bar" }, statusFilterControl(context.rerender),
        node("span", { class: "muted", role: "status" }, `${stillOpen} still open of ${knowledgeBase.questions.length}`)),
      addQuestionForm(context.rerender, context.environment.id),
      questionGroup("About the environment", environmentQuestions, context.rerender),
      taskQuestions.length > 0 && node("section", { class: "question-group" }, node("h4", {}, "About task ideas", node("span", { class: "section-count" }, String(taskQuestions.length))),
        taskGroups(taskQuestions).map(([candidateId, questions]) => node("div", { class: "question-candidate" },
          node("h5", {}, candidateTitle(candidateId)),
          questionCards(candidateId, questions, context.rerender)))));
  }

  return { render };
})();
