"use strict";
/* Environments: the researcher's description of a setting, and one growing notebook about it — a write-up of how the
   place works, the facts behind it, the questions not yet answered, interviews and interview guides.
   Research results are shown beside the researcher's notes and never written into them.
   Relies on core.js, runs.js, knowledge.js, questions.js, interviews.js and guides.js. */
(() => {
  const detailFields = [
    ["workflows", "Workflows", "Recurring work, decisions and outputs you already know about"],
    ["actors", "Actors", "People, teams and agents, their responsibilities and handoffs"],
    ["tools", "Tools and systems", "Records, systems, data access and action permissions"],
  ];
  const tabs = [
    { key: "account", label: "How it works" },
    { key: "facts", label: "What we know", count: () => knowledgeBase.findings.length },
    { key: "questions", label: "Open questions", count: () => knowledgeBase.questions.filter(question => unsettledStatuses.includes(question.status)).length },
    { key: "interviews", label: "Interviews", count: () => interviewsTab.count(detail.id) },
    { key: "guides", label: "Interview guides" },
    { key: "notes", label: "Notes" },
  ];
  let environments = [];
  let modelAvailable = false;
  let detail = null;
  let run = null;
  let currentTab = "account";
  let knowledgeError = "";
  let stopWatching = () => {};

  const lines = text => text.split("\n").map(line => line.trim()).filter(Boolean);
  const selectedId = () => { const [key, params] = parseHash(); return key === "environments" ? params.get("id") || "" : null; };
  const requestedTab = () => parseHash()[1].get("tab");

  async function loadList() {
    try {
      const result = await api("/api/environments");
      environments = result.environments;
      modelAvailable = result.model_available;
      renderList();
    } catch (error) {
      $("#environment-list").replaceChildren(node("p", { class: "empty", role: "alert" }, "Could not load environments. " + error.message));
    }
  }

  function renderList() {
    $("#environment-count").textContent = environments.length ? plural(environments.length, "environment") : "None yet.";
    $("#environment-list").replaceChildren(...(environments.length ? environments.map(listRow)
      : [node("p", { class: "empty" }, "No environments yet. Name one to start.")]));
  }

  function listRow(environment) {
    const counts = environment.candidate_counts;
    const total = counts.candidate + counts.shortlisted + counts.rejected;
    return node("a", { class: "environment-row", href: "#environments?id=" + encodeURIComponent(environment.id),
      "aria-current": environment.id === selectedId() ? "page" : null },
    node("strong", {}, environment.name),
    environment.description && node("span", { class: "environment-summary" }, environment.description),
    node("span", { class: "environment-meta" }, runBadge(environment.research_status, environment.research_status === "completed" ? "Researched" : undefined),
      plural(total, "task idea") + (counts.shortlisted ? ` · ${counts.shortlisted} shortlisted` : "")));
  }

  async function loadKnowledge(id) {
    try { await knowledgeBase.load(id); knowledgeError = ""; }
    catch (error) { knowledgeError = "Could not load the notebook. " + error.message; }
  }

  async function loadDetail() {
    stopWatching();
    const id = selectedId();
    renderList();
    if (!id) {
      detail = null; run = null;
      $("#environment-detail").replaceChildren(node("p", { class: "empty" }, "Choose an environment, or create one to start."));
      return;
    }
    try {
      [detail] = await Promise.all([api("/api/environments/" + encodeURIComponent(id)), loadKnowledge(id)]);
      run = detail.research;
      if (tabs.some(tab => tab.key === requestedTab())) currentTab = requestedTab();
      renderDetail();
      watch();
    } catch (error) {
      $("#environment-detail").replaceChildren(node("p", { class: "empty", role: "alert" }, error.message));
    }
  }

  function watch() {
    stopWatching();
    if (!runIsActive(run)) return;
    stopWatching = watchRun(run.id, async updated => {
      run = updated;
      rememberRun(updated);
      if (!runIsActive(updated)) { loadList(); await loadKnowledge(detail.id); }
      refresh();
    });
  }

  function onRunChange(updated) {
    run = updated;
    rememberRun(updated);
    refresh();
    watch();
    loadList();
  }

  /* What every tab is given: the environment, whether a model is connected, and ways to re-render or move between tabs. */
  function tabContext() {
    return {
      environment: detail, modelAvailable,
      rerender: refresh,
      isCurrent: key => currentTab === key,
      researchRunning: () => runIsActive(run),
      openTab: (key, focusId) => showTab(key, focusId),
      onResearchStarted: started => { flash("Research started."); currentTab = "account"; onRunChange(started); },
    };
  }

  // Re-renders the tab bar counts and the open tab, keeping the reader's place.
  function refresh() {
    if (!detail || !$("#environment-tab-panel")) return;
    const scroll = window.scrollY;
    renderTabBar();
    renderTab();
    window.scrollTo(0, scroll);
  }

  function showTab(key, focusId = "") {
    currentTab = key;
    history.replaceState(null, "", `#environments?id=${encodeURIComponent(detail.id)}&tab=${key}`);
    renderTabBar();
    renderTab(focusId);
    if (!focusId) $("#environment-tabs").scrollIntoView({ block: "nearest" });
  }

  function tabButton(tab) {
    const count = tab.count?.();
    const control = node("button", { type: "button", role: "tab", id: "environment-tab-" + tab.key, class: "environment-tab",
      "aria-selected": String(tab.key === currentTab), "aria-controls": "environment-tab-panel" },
    tab.label, Number.isInteger(count) && node("span", { class: "tab-count" }, String(count)));
    control.addEventListener("click", () => showTab(tab.key));
    return control;
  }

  function renderTabBar() {
    $("#environment-tabs").replaceChildren(...tabs.map(tabButton));
  }

  function renderTab(focusId = "") {
    const panel = $("#environment-tab-panel");
    panel.setAttribute("aria-labelledby", "environment-tab-" + currentTab);
    const context = tabContext();
    if (knowledgeError && ["facts", "questions"].includes(currentTab)) {
      panel.replaceChildren(node("p", { class: "empty", role: "alert" }, knowledgeError));
      return;
    }
    const renderers = {
      account: () => renderAccount(panel),
      facts: () => factsTab.render(panel, context, focusId),
      questions: () => questionsTab.render(panel, context),
      interviews: () => interviewsTab.render(panel, context),
      guides: () => guidesTab.render(panel, context),
      notes: () => panel.replaceChildren(notesForm()),
    };
    renderers[currentTab]();
  }

  function summaryLine() {
    const counts = detail.candidate_counts;
    const total = counts.candidate + counts.shortlisted + counts.rejected;
    return node("p", { class: "environment-task-count" }, plural(total, "task idea"),
      counts.shortlisted ? ` · ${counts.shortlisted} shortlisted` : "", counts.rejected ? ` · ${counts.rejected} rejected` : "");
  }

  function renderDetail() {
    $("#environment-detail").replaceChildren(
      node("div", { class: "environment-head" },
        node("div", {}, node("p", { class: "mono muted" }, detail.id), node("h2", { id: "environment-title" }, detail.name),
          detail.description && node("div", { class: "environment-description" }, summaryWithDetails(detail.description))),
        node("div", { class: "environment-actions" },
          node("a", { class: "button secondary", href: "#mining?environment=" + encodeURIComponent(detail.id) }, icon("target"), "Mine tasks"))),
      summaryLine(),
      node("div", { class: "environment-tabs", id: "environment-tabs", role: "tablist", "aria-label": "About this environment" }),
      node("div", { class: "environment-tab-panel", id: "environment-tab-panel", role: "tabpanel" }));
    renderTabBar();
    renderTab();
  }

  function textField(name, label, value, { rows = 0, hint = "", max = 6000 } = {}) {
    const id = "environment-field-" + name;
    const control = rows ? node("textarea", { id, name, rows, maxlength: max }) : node("input", { id, name, maxlength: max, required: name === "name" });
    control.value = value;
    return [node("label", { for: id }, label, name !== "name" && node("span", { class: "optional" }, "Optional")), control, hint && node("p", { class: "helper" }, hint)];
  }

  function notesForm() {
    const error = node("p", { class: "form-error", role: "alert", hidden: true });
    const saved = node("span", { class: "muted", role: "status" }, `Revision ${detail.revision} · saved ${formatDate(detail.updated_at)}`);
    const form = node("form", { class: "stacked-form environment-form" },
      textField("name", "Name", detail.name, { max: 120 }),
      textField("description", "Description", detail.description, { rows: 3, max: 2000 }),
      textField("notes", "Notes", detail.notes, { rows: 6, max: 20000, hint: "Your own notes. Research is saved separately and never changes them." }),
      node("details", { class: "context", open: detailFields.some(([name]) => detail[name]) || null },
        node("summary", {}, "Workflows, actors and tools"),
        detailFields.map(([name, label, hint]) => textField(name, label, detail[name], { rows: 3, hint }))),
      textField("sources", "Sources", detail.sources.join("\n"), { rows: 3, max: 18000, hint: "One per line: a link or a reference, with an optional note." }),
      textField("questions", "Research hints", detail.questions.join("\n"), { rows: 3, max: 10000, hint: "One per line. Research tries to answer these. To track one until answered, add it in Open questions." }),
      error,
      node("div", { class: "form-footer" }, saved, node("button", { class: "button primary", type: "submit" }, "Save changes")));
    form.addEventListener("submit", async event => {
      event.preventDefault(); showError(error, "");
      const submit = $("button[type=submit]", form); submit.disabled = true;
      const value = name => form.elements[name].value;
      try {
        const updated = await api("/api/environments/" + encodeURIComponent(detail.id), "PATCH", {
          revision: detail.revision, name: value("name"), description: value("description"), notes: value("notes"),
          workflows: value("workflows"), actors: value("actors"), tools: value("tools"),
          sources: lines(value("sources")), questions: lines(value("questions")) });
        detail = updated; run = updated.research;
        saved.textContent = `Revision ${detail.revision} · saved ${formatDate(detail.updated_at)}`;
        $("#environment-title").textContent = detail.name;
        flash("Environment saved.");
        loadList();
      } catch (failure) {
        showError(error, failure.message);
      } finally { submit.disabled = false; }
    });
    return form;
  }

  /* "How it works": the write-up of the shown research run, then the research runs and a way to start another. */
  function renderAccount(panel) {
    setContent(panel,
      run?.dossier ? dossierView(run) : node("div", { class: "dossier" }, node("h3", {}, "How this environment works"),
        node("p", { class: "empty" }, runIsActive(run) ? "The write-up appears when research finishes." : "No write-up yet. Run research to get one.")),
      node("section", { class: "environment-section" },
        node("h3", {}, "Research"),
        node("p", { class: "muted section-intro" }, "Search public sources for new facts."),
        researchForm(),
        runsView(),
        run && runProgress(run, onRunChange)));
  }

  function researchForm() {
    const focus = node("input", { id: "environment-focus", maxlength: 1500, placeholder: "For example: patient intake and queue reporting" });
    const launch = node("button", { class: "button primary", type: "submit", disabled: !modelAvailable || runIsActive(run) || null }, "Research environment");
    const error = node("p", { class: "form-error", role: "alert", hidden: true });
    const form = node("form", { class: "research-launch" },
      node("label", { for: "environment-focus" }, "Research focus", node("span", { class: "optional" }, "Optional")),
      node("div", { class: "source-link-row" }, focus, launch),
      node("p", { class: "helper" }, modelAvailable
        ? "Covers workflows, systems, and rules and oversight, then updates the write-up. Each fact keeps its exact quote."
        : "Connect the model provider (OPENROUTER_API_KEY) on the server to run research."),
      error);
    form.addEventListener("submit", async event => {
      event.preventDefault(); showError(error, ""); launch.disabled = true;
      try { onRunChange(await api(`/api/environments/${encodeURIComponent(detail.id)}/research`, "POST", { focus: focus.value })); }
      catch (failure) { showError(error, failure.message); launch.disabled = false; }
    });
    return form;
  }

  async function setUseInMining(summary, use, control) {
    control.disabled = true;
    try {
      const updated = await api("/api/research-runs/" + encodeURIComponent(summary.id), "PATCH", { use_in_mining: use });
      rememberRun(updated);
      if (run?.id === updated.id) run = updated;
      await loadKnowledge(detail.id);
      refresh();
    } catch (failure) { flash(failure.message); control.checked = !use; control.disabled = false; }
  }

  // Keep the environment's list of research runs in step with a run fetched or changed since the detail loaded.
  function rememberRun(updated) {
    if (!detail || updated.kind !== "environment") return;
    const summary = { id: updated.id, kind: updated.kind, status: updated.status,
      environment_revision: updated.environment_revision, created_at: updated.created_at, updated_at: updated.updated_at,
      focus: updated.inputs?.focus || "", question_ids: updated.inputs?.question_ids || [],
      finding_count: updated.findings.length, use_in_mining: updated.use_in_mining };
    const index = detail.research_runs.findIndex(existing => existing.id === updated.id);
    if (index === -1) detail.research_runs.unshift(summary);
    else detail.research_runs[index] = summary;
  }

  async function openRun(summary) {
    try { run = await api("/api/research-runs/" + encodeURIComponent(summary.id)); refresh(); watch(); }
    catch (failure) { flash(failure.message); }
  }

  function runLabel(summary) {
    const focus = summary.focus ? `“${summary.focus}”` : "No focus";
    const asked = summary.question_ids?.length ? ` · researched ${plural(summary.question_ids.length, "question")}` : "";
    return `${formatDate(summary.created_at)} · ${focus}${asked} · ${plural(summary.finding_count, "fact")}`;
  }

  function runRow(summary) {
    const shown = summary.id === run?.id;
    const use = node("input", { type: "checkbox", checked: summary.use_in_mining || null, "aria-label": "Use in task mining: " + runLabel(summary) });
    use.addEventListener("change", () => setUseInMining(summary, use.checked, use));
    const open = shown ? node("span", { class: "muted" }, "Write-up shown") : button("Show its write-up", "secondary");
    if (!shown) open.addEventListener("click", () => openRun(summary));
    return node("li", { class: "run-choice" + (shown ? " current" : "") },
      node("label", { class: "run-choice-use" }, use, " Use in task mining"),
      node("span", { class: "run-choice-label" }, runLabel(summary), " ", runBadge(summary.status)), open);
  }

  function runsView() {
    const summaries = detail.research_runs;
    if (!summaries.length) return node("p", { class: "empty" }, "Not researched yet.");
    const used = summaries.filter(summary => summary.use_in_mining).length;
    return node("div", { class: "run-choices" },
      node("h4", {}, `Research runs (${summaries.length})`),
      node("p", { class: "muted", title: "Facts found only by runs you switch off are left out of task mining." }, used
        ? `Task mining uses ${used} of ${summaries.length}.`
        : "None used. Task mining will rely on interviews and its own research."),
      node("ul", {}, summaries.map(runRow)));
  }

  // Links from the write-up to the facts it rests on, in What we know. Older write-ups cite run-local finding IDs.
  function factRefs(ids) {
    const cited = run.dossier.cited_findings || [];
    const facts = [...new Set(ids.map(reference => knowledgeBase.findingForRunReference(run.id, reference)
      || cited.find(fact => fact.id === reference)).filter(Boolean))];
    return facts.length ? node("span", { class: "finding-refs" }, facts.map(fact => node("a", { href: "#", "data-fact": fact.id, title: fact.statement }, fact.id)))
      : null;
  }

  // Only an assumption earns a badge: sourced is the norm.
  const assumptionBadge = item => item.basis !== "sourced" && node("span", { class: "basis basis-assumption" }, "Assumption");

  /* The write-up: each paragraph and workflow as one line, with the full text and the facts behind it on request. */
  function dossierView(current) {
    const dossier = current.dossier;
    const peopleAndSystems = flow => [flow.actors.length && "People: " + flow.actors.join(", "),
      flow.systems.length && "Systems: " + flow.systems.join(", ")].filter(Boolean).join(" · ");
    return node("div", { class: "dossier" },
      node("h3", {}, "How this environment works"),
      node("p", { class: "muted" }, `Written by research on ${formatDate(current.created_at)}.`),
      dossier.note && node("p", { class: "run-warning" }, dossier.note),
      node("ul", { class: "dossier-items" }, dossier.overview.map(item => node("li", { class: "dossier-paragraph" },
        assumptionBadge(item), summaryWithDetails(item.text, factRefs(item.finding_ids))))),
      dossier.workflows.length > 0 && [node("h4", {}, "Workflows"), node("ul", { class: "dossier-items" }, dossier.workflows.map(flow =>
        node("li", {}, node("strong", {}, flow.name), " ", assumptionBadge(flow),
          summaryWithDetails(flow.description, [peopleAndSystems(flow) && node("p", { class: "muted" }, peopleAndSystems(flow)), factRefs(flow.finding_ids)]))))],
      dossier.open_questions.length > 0 && node("details", { class: "context" },
        node("summary", {}, `Questions the write-up leaves open (${dossier.open_questions.length})`),
        node("ul", {}, dossier.open_questions.map(question => node("li", {}, question)))));
  }

  $("#environment-detail").addEventListener("click", event => {
    const link = event.target.closest("[data-fact]");
    if (!link) return;
    event.preventDefault();
    showTab("facts", link.dataset.fact);
  });

  $("#environment-create-form").addEventListener("submit", async event => {
    event.preventDefault(); showError($("#environment-create-error"), "");
    const submit = $("button[type=submit]", event.currentTarget); submit.disabled = true;
    try {
      const created = await api("/api/environments", "POST", { name: $("#environment-name").value,
        description: $("#environment-description").value, request_id: crypto.randomUUID?.() || `${Date.now()}-${Math.random()}` });
      event.target.reset();
      await loadList();
      location.hash = "#environments?id=" + encodeURIComponent(created.id);
    } catch (error) { showError($("#environment-create-error"), error.message); }
    finally { submit.disabled = false; }
  });

  // Reload whenever the page is opened, so counts, facts and research reflect work done elsewhere.
  function route() {
    if (selectedId() === null) { stopWatching(); return; }
    loadList().then(loadDetail);
  }
  window.addEventListener("hashchange", route);
  route();
})();
