"use strict";
/* Environments: the researcher's description of a setting, and background research into how it works.
   Research results are shown beside the researcher's notes and never written into them. Relies on core.js and runs.js. */
(() => {
  const kindNames = { workflow: "Workflow", actor: "Actor", system: "System", permission: "Permission", constraint: "Constraint",
    incentive: "Incentive", oversight: "Oversight", other: "Other" };
  const reviewNames = { unreviewed: "Unreviewed", accepted: "Accepted", dismissed: "Dismissed" };
  const detailFields = [
    ["workflows", "Workflows", "Recurring work, decisions and outputs you already know about"],
    ["actors", "Actors", "People, teams and agents, their responsibilities and handoffs"],
    ["tools", "Tools and systems", "Records, systems, data access and action permissions"],
  ];
  let environments = [];
  let modelAvailable = false;
  let detail = null;
  let run = null;
  let stopWatching = () => {};

  const lines = text => text.split("\n").map(line => line.trim()).filter(Boolean);
  const selectedId = () => { const [key, params] = parseHash(); return key === "environments" ? params.get("id") || "" : null; };
  const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;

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
      plural(total, "task candidate") + (counts.shortlisted ? ` · ${counts.shortlisted} shortlisted` : "")));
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
      detail = await api("/api/environments/" + encodeURIComponent(id));
      run = detail.research;
      renderDetail();
      watch();
    } catch (error) {
      $("#environment-detail").replaceChildren(node("p", { class: "empty", role: "alert" }, error.message));
    }
  }

  function watch() {
    stopWatching();
    if (!runIsActive(run)) return;
    stopWatching = watchRun(run.id, updated => {
      run = updated;
      renderResearch();
      if (!runIsActive(updated)) loadList();
    });
  }

  function onRunChange(updated) {
    run = updated;
    renderResearch();
    watch();
    loadList();
  }

  function textField(name, label, value, { rows = 0, hint = "", max = 6000 } = {}) {
    const id = "environment-field-" + name;
    const control = rows ? node("textarea", { id, name, rows, maxlength: max }) : node("input", { id, name, maxlength: max, required: name === "name" });
    control.value = value;
    return [node("label", { for: id }, label, name !== "name" && node("span", { class: "optional" }, "Optional")), control, hint && node("p", { class: "helper" }, hint)];
  }

  function renderDetail() {
    const counts = detail.candidate_counts;
    const total = counts.candidate + counts.shortlisted + counts.rejected;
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
      textField("questions", "Questions", detail.questions.join("\n"), { rows: 3, max: 10000, hint: "One per line. Research tries to answer these." }),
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
        renderResearch();
        loadList();
      } catch (failure) {
        showError(error, failure.message);
      } finally { submit.disabled = false; }
    });
    $("#environment-detail").replaceChildren(
      node("div", { class: "environment-head" },
        node("div", {}, node("p", { class: "mono muted" }, detail.id), node("h2", { id: "environment-title" }, detail.name)),
        node("div", { class: "environment-actions" },
          node("a", { class: "button secondary", href: "#mining?environment=" + encodeURIComponent(detail.id) }, icon("target"), "Mine tasks"))),
      node("p", { class: "environment-task-count" }, plural(total, "task candidate"),
        counts.shortlisted ? ` · ${counts.shortlisted} shortlisted` : "", counts.rejected ? ` · ${counts.rejected} rejected` : ""),
      node("section", { class: "environment-section" }, node("h3", {}, "Overview"), form),
      node("section", { class: "environment-section", id: "environment-research" }));
    renderResearch();
  }

  function renderResearch() {
    const container = $("#environment-research");
    if (!container || !detail) return;
    const focus = node("input", { id: "environment-focus", maxlength: 1500, placeholder: "For example: patient intake and queue reporting" });
    const launch = node("button", { class: "button primary", type: "submit", disabled: !modelAvailable || runIsActive(run) || null }, "Research environment");
    const error = node("p", { class: "form-error", role: "alert", hidden: true });
    const form = node("form", { class: "research-launch" },
      node("label", { for: "environment-focus" }, "Research focus", node("span", { class: "optional" }, "Optional")),
      node("div", { class: "source-link-row" }, focus, launch),
      node("p", { class: "helper" }, modelAvailable
        ? "Three research strands search public sources for workflows and responsibilities, systems and permissions, and constraints and oversight. A final step writes a sourced account. Your notes and questions guide the search."
        : "Connect the model provider (OPENROUTER_API_KEY) on the server to run research."),
      error);
    form.addEventListener("submit", async event => {
      event.preventDefault(); showError(error, ""); launch.disabled = true;
      try { onRunChange(await api(`/api/environments/${encodeURIComponent(detail.id)}/research`, "POST", { focus: focus.value })); }
      catch (failure) { showError(error, failure.message); launch.disabled = false; }
    });
    container.replaceChildren(...[
      node("h3", {}, "Research"),
      node("p", { class: "muted section-intro" }, "Findings are suggestions with their sources. Accept or dismiss them; dismissed findings are left out of task mining."),
      form,
      run ? [runProgress(run, onRunChange), dossierView(run), findingsView(run), gapsView(run)]
        : node("p", { class: "empty" }, "Not researched yet."),
      historyView()].flat().filter(isRenderable));
  }

  function findingRefs(ids) {
    return ids.length ? node("span", { class: "finding-refs" }, ids.map(id => node("a", { href: "#", "data-finding": id }, id)))
      : null;
  }

  function dossierView(current) {
    const dossier = current.dossier;
    if (!dossier) return null;
    const basis = item => node("span", { class: "basis basis-" + item.basis }, item.basis === "sourced" ? "Sourced" : "Assumption");
    return node("div", { class: "dossier" },
      node("h4", {}, "How this environment works"),
      dossier.note && node("p", { class: "run-warning" }, dossier.note),
      dossier.overview.map(item => node("p", { class: "dossier-paragraph" }, basis(item), " ", item.text, " ", findingRefs(item.finding_ids))),
      dossier.workflows.length > 0 && [node("h4", {}, "Workflows"), node("ul", { class: "dossier-workflows" }, dossier.workflows.map(flow =>
        node("li", {}, node("strong", {}, flow.name), " ", basis(flow), node("p", {}, flow.description),
          (flow.actors.length || flow.systems.length) && node("p", { class: "muted" },
            [flow.actors.length && "Actors: " + flow.actors.join(", "), flow.systems.length && "Systems: " + flow.systems.join(", ")].filter(Boolean).join(" · ")),
          findingRefs(flow.finding_ids))))],
      dossier.open_questions.length > 0 && [node("h4", {}, "Open questions"), node("ul", {}, dossier.open_questions.map(question => node("li", {}, question)))]);
  }

  function findingsView(current) {
    if (!current.findings.length) return null;
    const strands = current.steps.filter(step => step.kind === "strand");
    return node("div", { class: "findings" }, node("h4", {}, `Findings (${current.findings.length})`),
      strands.map(strand => {
        const findings = current.findings.filter(finding => finding.strand === strand.key);
        return findings.length > 0 && node("section", { class: "finding-group" }, node("h5", {}, strand.title), findings.map(finding => findingView(current, finding)));
      }));
  }

  function findingView(current, finding) {
    const review = async (value, control) => {
      control.disabled = true;
      try { run = await api(`/api/research-runs/${encodeURIComponent(current.id)}/findings/${encodeURIComponent(finding.id)}`, "PATCH", { review: value }); renderResearch(); }
      catch (failure) { flash(failure.message); control.disabled = false; }
    };
    const actions = finding.review === "unreviewed"
      ? [["accepted", "Accept"], ["dismissed", "Dismiss"]] : [["unreviewed", "Undo"]];
    return node("article", { class: "finding review-" + finding.review, id: "finding-" + finding.id },
      node("div", { class: "finding-head" }, node("span", { class: "tag" }, kindNames[finding.kind] || finding.kind),
        node("span", { class: "mono muted" }, finding.id), node("span", { class: "finding-review" }, reviewNames[finding.review])),
      node("p", {}, finding.statement),
      node("blockquote", { class: "fact-quote" }, finding.quote, sourceCitation(finding)),
      node("div", { class: "finding-actions" }, actions.map(([value, label]) => {
        const control = button(label, "secondary");
        control.addEventListener("click", () => review(value, control));
        return control;
      })));
  }

  function gapsView(current) {
    const gaps = current.steps.filter(step => step.kind === "strand" && step.status === "done").flatMap(step => step.gaps || []);
    if (!gaps.length) return null;
    return node("div", { class: "gaps" }, node("h4", {}, "Gaps in the research"),
      node("ul", {}, gaps.map(gap => node("li", {}, node("strong", {}, gap.question), " ", node("span", { class: "muted" }, gap.reason)))));
  }

  function historyView() {
    const earlier = detail.research_runs.filter(summary => summary.id !== run?.id);
    if (!earlier.length) return null;
    return node("details", { class: "context run-history" }, node("summary", {}, `Other research runs (${earlier.length})`),
      node("ul", {}, earlier.map(summary => {
        const open = button(`${formatDate(summary.created_at)} · revision ${summary.environment_revision}`, "secondary");
        open.addEventListener("click", async () => {
          try { run = await api("/api/research-runs/" + encodeURIComponent(summary.id)); renderResearch(); watch(); }
          catch (failure) { flash(failure.message); }
        });
        return node("li", {}, open, " ", runBadge(summary.status));
      })));
  }

  $("#environment-detail").addEventListener("click", event => {
    const link = event.target.closest("[data-finding]");
    if (!link) return;
    event.preventDefault();
    const target = document.getElementById("finding-" + link.dataset.finding);
    if (target) { target.scrollIntoView({ behavior: "smooth", block: "center" }); target.classList.add("highlight"); setTimeout(() => target.classList.remove("highlight"), 1600); }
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

  // Reload whenever the page is opened, so counts and research reflect work done elsewhere.
  function route() {
    if (selectedId() === null) { stopWatching(); return; }
    loadList().then(loadDetail);
  }
  window.addEventListener("hashchange", route);
  route();
})();
