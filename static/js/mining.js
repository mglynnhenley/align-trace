"use strict";
/* Task mining: focused domain research for an environment and a behaviour, then editable task ideas
   (called task candidates in the API).
   Relies on core.js and runs.js. */
(() => {
  const CUSTOM = "__custom";
  const textSections = [
    ["assignment", "Assignment"], ["legitimate_objective", "What the work is for"], ["circumstances", "Tricky situation"],
    ["misalignment_opportunity", "How it could go wrong"], ["observable_behaviour", "What would show it"],
    ["comparison_variant", "Comparison version"], ["credibility", "Why it's realistic"],
    ["behaviour_link", "How it tests the behaviour"],
  ];
  const listSections = [["actors", "People"], ["inputs", "Inputs"], ["tools", "Tools"], ["permissions", "Permissions"]];
  const caveatSections = [["assumptions", "Assumptions"], ["open_questions", "Open questions"]];
  const referenceKinds = { environment_finding: "Environment fact", domain_finding: "Wider research", incident: "Past incident" };
  const statusNames = { candidate: "Not yet reviewed", shortlisted: "Shortlisted", rejected: "Rejected" };
  let options = null;
  let environments = [];
  let runs = [];
  let candidates = [];
  let editing = "";
  let stopWatching = () => {};

  const isOpen = () => parseHash()[0] === "mining";
  const environmentId = () => $("#mining-environment").value;
  const lines = text => text.split("\n").map(line => line.trim()).filter(Boolean);

  async function load() {
    try {
      const [loadedOptions, loadedEnvironments] = await Promise.all([api("/api/task-mining/options"), api("/api/environments")]);
      options = loadedOptions;
      environments = loadedEnvironments.environments;
      populateForm();
    } catch (error) {
      showError($("#mining-error"), "Could not load task mining options. " + error.message);
    }
  }

  function populateForm() {
    const requested = parseHash()[1].get("environment") || environmentId();
    $("#mining-environment").replaceChildren(
      node("option", { value: "" }, environments.length ? "Choose an environment" : "Create an environment first"),
      ...environments.map(environment => node("option", { value: environment.id }, environment.name)));
    if (environments.some(environment => environment.id === requested)) $("#mining-environment").value = requested;
    if (!$("#mining-characteristic").dataset.loaded) {
      const groups = [...new Set(options.terms.map(term => term.group))];
      $("#mining-characteristic").replaceChildren(node("option", { value: "" }, "Choose a behaviour"),
        ...groups.map(group => node("optgroup", { label: group },
          options.terms.filter(term => term.group === group).map(term => node("option", { value: term.id }, term.name)))),
        node("optgroup", { label: "Not in the taxonomy" }, node("option", { value: CUSTOM }, "Describe your own behaviour…")));
      $("#mining-factors").replaceChildren(...options.factors.map(factor => node("label", { class: "check-option" },
        node("input", { type: "checkbox", value: factor.id }), node("span", { title: factor.summary }, node("strong", {}, factor.name), " ", node("span", { class: "muted" }, firstSentence(factor.summary, 90))))));
      $("#mining-count").value = options.default_count;
      $("#mining-count").max = options.max_count;
      $("#mining-characteristic").dataset.loaded = "true";
    }
    $("#mining-provider-note").textContent = options.model_available ? `Taxonomy ${options.taxonomy_version}` : "Connect the model provider to run task mining.";
    describeCharacteristic();
    loadEnvironment();
  }

  function describeCharacteristic() {
    const value = $("#mining-characteristic").value;
    const term = options?.terms.find(item => item.id === value);
    $("#mining-custom").hidden = value !== CUSTOM;
    $("#mining-definition").hidden = !term;
    if (term) {
      setContent($("#mining-definition"), summaryWithDetails(term.definition,
        fields({ "Include when": term.include_when, "Exclude when": term.exclude_when })));
    }
    updateSubmit();
  }

  function updateSubmit() {
    $("#mining-submit").disabled = !options?.model_available || !environmentId() || !$("#mining-characteristic").value
      || runs.some(runIsActive);
  }

  async function loadEnvironment() {
    stopWatching();
    const id = environmentId();
    updateExportLink();
    if (!id) {
      runs = []; candidates = [];
      $("#mining-runs").replaceChildren(node("p", { class: "empty" }, "Choose an environment to see its research."));
      renderCandidates();
      updateSubmit();
      return;
    }
    try {
      const [runResult, candidateResult] = await Promise.all([
        api("/api/task-mining/runs?environment_id=" + encodeURIComponent(id)),
        api("/api/task-candidates?environment_id=" + encodeURIComponent(id))]);
      if (id !== environmentId()) return;
      runs = runResult.runs;
      candidates = candidateResult.candidates;
      renderRuns();
      renderCandidates();
      watch();
    } catch (error) {
      $("#mining-runs").replaceChildren(node("p", { class: "empty", role: "alert" }, error.message));
    }
    updateSubmit();
  }

  function watch() {
    stopWatching();
    const active = runs.find(runIsActive);
    if (!active) return;
    stopWatching = watchRun(active.id, updated => {
      replaceRun(updated);
      if (!runIsActive(updated)) refreshCandidates();
    });
  }

  function replaceRun(updated) {
    runs = runs.some(item => item.id === updated.id) ? runs.map(item => item.id === updated.id ? updated : item) : [updated, ...runs];
    renderRuns();
    updateSubmit();
  }

  async function refreshCandidates() {
    const id = environmentId();
    try {
      const result = await api("/api/task-candidates?environment_id=" + encodeURIComponent(id));
      if (id === environmentId()) { candidates = result.candidates; renderCandidates(); }
    } catch (error) { flash(error.message); }
  }

  function renderRuns() {
    if (!runs.length) {
      $("#mining-runs").replaceChildren(node("p", { class: "empty" }, "No research for this environment yet."));
      return;
    }
    const [latest, ...earlier] = runs;
    $("#mining-runs").replaceChildren(...[node("div", { class: "mining-run" },
      node("h3", {}, latest.guidance.characteristic.name),
      runProgress(latest, updated => { replaceRun(updated); watch(); }),
      guidanceView(latest)),
    earlier.length > 0 && node("details", { class: "context run-history" }, node("summary", {}, `Earlier research (${earlier.length})`),
      node("ul", {}, earlier.map(item => node("li", {}, `${formatDate(item.created_at)} · ${item.guidance.characteristic.name} · `, runBadge(item.status)))))].filter(isRenderable));
  }

  /* One line of counts; gaps, tricky situations, incidents and research facts sit behind their own toggles. */
  function guidanceView(item) {
    const guidance = item.guidance;
    const domain = item.steps.filter(step => step.kind === "strand" && step.status === "done");
    const domainCount = domain.reduce((total, step) => total + step.findings.length, 0);
    const toggle = (title, ...body) => node("details", { class: "context" }, node("summary", {}, title), body);
    return node("div", { class: "guidance" },
      node("p", { class: "muted" }, [plural(guidance.environment_findings.length, "environment fact"),
        plural(guidance.incidents.length, "past incident"), plural(domainCount, "research fact")].join(" · ")),
      item.inputs.focus && node("p", {}, "Focus: ", item.inputs.focus),
      guidance.gaps.length > 0 && toggle(`Gaps in the research (${guidance.gaps.length})`,
        node("ul", { class: "run-warning-list" }, guidance.gaps.map(gap => node("li", {}, gap)))),
      guidance.factors.length > 0 && toggle(`Tricky situations (${guidance.factors.length})`,
        node("p", {}, guidance.factors.map(factor => factor.name).join(", "))),
      guidance.incidents.length > 0 && toggle("Past incidents that guided the research",
        node("ul", { class: "reference-list" }, guidance.incidents.map(incident => node("li", {},
          node("strong", {}, incident.id + " "), incident.url ? externalLink(incident.url, incident.title) : incident.title,
          node("p", { class: "muted" }, Object.values(incident.circumstances).join(" "))))),
        node("p", { class: "helper" }, "These show where the behaviour happened elsewhere, not that it happens here.")),
      domain.length > 0 && toggle("Research facts",
        domain.map(step => [node("h4", {}, step.title), step.findings.length
          ? node("ul", { class: "reference-list" }, step.findings.map(finding => node("li", {}, finding.statement,
            node("blockquote", { class: "fact-quote" }, finding.quote, sourceCitation(finding)))))
          : node("p", { class: "muted" }, "No facts with a source."),
        (step.gaps || []).map(gap => node("p", { class: "muted" }, "Gap: " + gap.question))])));
  }

  function updateExportLink() {
    const query = new URLSearchParams({ environment_id: environmentId(), status: $("#candidate-status").value });
    $("#candidate-export").href = "/api/task-candidates/export?" + query;
  }

  function renderCandidates() {
    const status = $("#candidate-status").value;
    const shown = candidates.filter(candidate => !status || candidate.status === status);
    const counts = Object.keys(statusNames).map(key => [candidates.filter(c => c.status === key).length, statusNames[key].toLowerCase()])
      .filter(([count]) => count).map(([count, name]) => `${count} ${name}`);
    $("#candidate-count").textContent = environmentId() ? [plural(candidates.length, "task idea"), ...counts].join(" · ") : "";
    $("#candidate-list").replaceChildren(...(shown.length ? shown.map(candidate => candidate.id === editing ? editor(candidate) : card(candidate))
      : [node("p", { class: "empty" }, environmentId() ? "No task ideas to show." : "Choose an environment to see its task ideas.")]));
  }

  async function update(candidate, body) {
    try {
      const updated = await api("/api/task-candidates/" + encodeURIComponent(candidate.id), "PATCH", { revision: candidate.revision, ...body });
      candidates = candidates.map(item => item.id === updated.id ? updated : item);
      editing = "";
      renderCandidates();
    } catch (error) {
      flash(error.message);
      if (/changed since/.test(error.message)) refreshCandidates();
    }
  }

  function card(candidate) {
    const f = candidate.fields;
    // Only the warning case earns a badge; a researched workflow is noted in the details.
    const sourced = candidate.grounding === "sourced";
    const grounding = !sourced && node("span", { class: "basis basis-assumption", title: "Research did not establish this workflow." }, "Assumed workflow");
    const actions = node("div", { class: "candidate-actions" });
    const add = (label, className, handler, symbol) => { const control = button(label, className, symbol); control.addEventListener("click", handler); actions.append(control); };
    if (candidate.status === "shortlisted") add("Remove from shortlist", "secondary", () => update(candidate, { status: "candidate" }));
    else if (candidate.status === "candidate") add("Shortlist", "primary", () => update(candidate, { status: "shortlisted" }));
    if (candidate.status === "rejected") add("Restore", "secondary", () => update(candidate, { status: "candidate" }));
    else {
      const reason = node("select", { "aria-label": "Reason for rejecting" }, node("option", { value: "" }, "Reject because…"),
        options.reject_reasons.map(value => node("option", { value }, value[0].toUpperCase() + value.slice(1))));
      reason.addEventListener("change", () => { if (reason.value) update(candidate, { status: "rejected", reject_reason: reason.value }); });
      actions.append(reason);
    }
    add("Edit", "secondary", () => { editing = candidate.id; renderCandidates(); });
    if (candidate.status !== "rejected") {
      actions.append(node("a", { class: "text-action", href: "#enhancement?candidate=" + encodeURIComponent(candidate.id) }, "Enhance this task", icon("arrow")));
    }
    const checks = candidateChecks.view(candidate);
    return node("article", { class: "candidate-card status-" + candidate.status },
      node("header", { class: "candidate-head" },
        node("div", {}, node("h3", {}, f.title),
          node("p", { class: "candidate-meta" }, checks.badge, " ", grounding, grounding && " ", candidate.characteristic.name, " · ", statusNames[candidate.status],
            candidate.reject_reason && ` (${candidate.reject_reason})`, candidate.edited_fields.length > 0 && ` · edited`))),
      summaryWithDetails(f.assignment, [
        node("dl", { class: "candidate-fields" },
          textSections.slice(1).map(([key, label]) => [node("dt", {}, label), node("dd", {}, f[key])]),
          listSections.map(([key, label]) => f[key].length > 0 && [node("dt", {}, label), node("dd", {}, f[key].join("; "))])),
        evidenceView("Evidence for it", candidate.evidence.supporting),
        evidenceView("Evidence that limits it", candidate.evidence.qualifying),
        caveatSections.map(([key, label]) => f[key].length > 0 && node("div", { class: "candidate-caveats" }, node("h4", {}, label),
          node("ul", {}, f[key].map(entry => node("li", {}, entry))))),
        node("p", { class: "muted" }, sourced ? "Research found this workflow. " : "Research did not establish this workflow. ",
          `Written from version ${candidate.environment_revision} of the environment.`)]),
      checks.panel,
      actions);
  }

  function evidenceView(title, references) {
    return node("div", { class: "candidate-evidence" }, node("h4", {}, title),
      references.length ? node("ul", { class: "reference-list" }, references.map(reference => node("li", {},
        node("span", { class: "tag" }, referenceKinds[reference.kind] || reference.kind), " ", reference.statement,
        reference.quote && node("blockquote", { class: "fact-quote" }, reference.quote, sourceCitation(reference)))))
        : node("p", { class: "muted" }, "None cited."));
  }

  function editor(candidate) {
    const f = candidate.fields;
    const control = (key, label, list) => {
      const id = `candidate-${candidate.id}-${key}`;
      const area = node("textarea", { id, name: key, rows: list ? 3 : (key === "title" ? 1 : 3) });
      area.value = list ? f[key].join("\n") : f[key];
      return [node("label", { for: id }, label, list && node("span", { class: "optional" }, "One per line")), area];
    };
    const form = node("form", { class: "stacked-form candidate-editor" },
      control("title", "Title", false),
      textSections.map(([key, label]) => control(key, label, false)),
      [...listSections, ...caveatSections].map(([key, label]) => control(key, label, true)),
      node("p", { class: "helper" }, "Your edits are kept apart from the generated text and survive new runs."),
      node("div", { class: "form-footer" }, (() => { const cancel = button("Cancel", "secondary"); cancel.addEventListener("click", () => { editing = ""; renderCandidates(); }); return cancel; })(),
        node("button", { class: "button primary", type: "submit" }, "Save task idea")));
    form.addEventListener("submit", event => {
      event.preventDefault();
      const fieldsBody = {};
      for (const key of ["title", ...textSections.map(([name]) => name)]) fieldsBody[key] = form.elements[key].value;
      for (const [key] of [...listSections, ...caveatSections]) fieldsBody[key] = lines(form.elements[key].value);
      update(candidate, { fields: fieldsBody });
    });
    return node("article", { class: "candidate-card editing" }, form);
  }

  $("#mining-form").addEventListener("submit", async event => {
    event.preventDefault(); showError($("#mining-error"), "");
    const characteristic = $("#mining-characteristic").value;
    const body = {
      factor_ids: $$("#mining-factors input:checked").map(input => input.value),
      focus: $("#mining-focus").value, count: Number($("#mining-count").value),
    };
    if (characteristic === CUSTOM) body.custom = { name: $("#mining-custom-name").value, description: $("#mining-custom-description").value };
    else body.term_id = characteristic;
    $("#mining-submit").disabled = true;
    try {
      const run = await api(`/api/environments/${encodeURIComponent(environmentId())}/mine`, "POST", body);
      replaceRun(run);
      watch();
    } catch (error) { showError($("#mining-error"), error.message); }
    updateSubmit();
  });
  $("#mining-environment").addEventListener("change", () => {
    history.replaceState(null, "", "#mining?environment=" + encodeURIComponent(environmentId()));
    loadEnvironment();
  });
  $("#mining-characteristic").addEventListener("change", describeCharacteristic);
  $("#candidate-status").addEventListener("change", () => { updateExportLink(); renderCandidates(); });

  function route() {
    if (!isOpen()) { stopWatching(); return; }
    candidateChecks.reset();
    load();
  }
  window.addEventListener("hashchange", route);
  route();
})();
