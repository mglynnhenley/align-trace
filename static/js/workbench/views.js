"use strict";
/* Legacy workbench: page rendering for intake, ledger, catalog, conditions, ideas and saved drafts. */

function documentationBadge(documentation) {
  if (!documentation) return node("span", { class: "muted" }, "—");
  const missing = documentation.missing?.length && documentation.status !== "unprofiled"
    ? " Missing: " + documentation.missing.map(key => coreFactNames[key] || key).join(", ") + "." : "";
  return node("span", { class: "doc-badge doc-" + documentation.status,
    title: documentationHelp[documentation.status] + missing }, documentationNames[documentation.status]);
}

function notifyIncidentIntake(result, message) {
  const failures = result.analysis_errors || [];
  if (failures.length) {
    showError($("#workspace-error"), "Incidents were saved, but automatic reward-hacking analysis failed: " +
      failures.map(({ id, error }) => id + ": " + error).join("; ") + " Open the incident to retry analysis.");
  }
  flash(message + (failures.length ? " Automatic analysis failed for " + failures.length +
    (failures.length === 1 ? " incident." : " incidents.") : ""));
}

function replaceOptions(select, options) {
  const previous = select.value;
  select.replaceChildren(...options);
  if ([...select.options].some(option => option.value === previous)) select.value = previous;
}

function renderWorkspaceStatus() {
  $("#types-count").textContent = workspace.catalog.types.length;
  $("#circumstances-count").textContent = workspace.catalog.circumstances.length;
  $("#evidence-total").textContent = workspace.catalog.evidence.length;
  $("#connection-status").textContent = "Workbook loaded";
  $(".workspace-status").setAttribute("data-ready", "");
}

function renderCatalogFilters() {
  const typeOptions = () => workspace.catalog.types.map(row =>
    new Option(row["Type ID"] + " · " + row["Name"], row["Type ID"]));
  replaceOptions($("#ledger-type"), [new Option("All types", ""), ...typeOptions()]);
  replaceOptions($("#idea-type"), [new Option("Any type", ""), ...typeOptions()]);
  replaceOptions($("#idea-circumstance"), [new Option("Any condition", ""), ...workspace.catalog.circumstances.map(row =>
    new Option(row["Circumstance ID"] + " · " + row.Label, row["Circumstance ID"]))]);
}

function renderIndustryFilters() {
  const industries = new Set((workspace.scenarios || []).map(scenario => scenario.industry));
  replaceOptions($("#finder-industry"), [new Option("All industries", ""),
    ...Array.from(industries, value => new Option(value, value))]);
  const feedIndustries = new Map((workspace.industry_ideas || [])
    .map(idea => [idea.industry.toLowerCase(), idea.industry]));
  replaceOptions($("#ideas-industry"), [new Option("All industries", ""), ...Array.from(feedIndustries).sort()
    .map(([value, label]) => new Option(label, value))]);
  for (const [key, label] of feedIndustries) {
    if (![...industries].some(industry => industry.toLowerCase() === key)) industries.add(label);
  }
  $("#idea-industries").replaceChildren(...Array.from(industries).sort().map(value => node("option", { value })));
}

function renderTaskMiningAvailability() {
  const mine = $("#ideator-form button[type=submit]");
  mine.disabled = !workspace.research_available || mine.hasAttribute("aria-busy");
  const researchStatus = $("#research-status");
  researchStatus.hidden = workspace.research_available;
  researchStatus.textContent = "Task mining needs a model connection.";
}

function table(columns, rows) {
  const header = node("tr", {}, columns.map(([text, classes]) =>
    node("th", { scope: "col", class: classes }, text)));
  return node("div", { class: "table-scroll" }, node("table", {},
    node("thead", {}, header), node("tbody", {}, rows)));
}

function labels(ids) {
  return ids.length ? ids.map(id => node("span", { class: "tag" }, id))
    : node("span", { class: "muted" }, "—");
}

function selectedWorkflow() {
  return (workspace.industry_ideas || []).find(idea => idea.id === $("#idea-feed-id").value)
    || (workspace.scenarios || []).find(scenario => scenario.id === $("#idea-scenario").value);
}

function startTaskMining({ origin, title, brief = "", source = "", scenarioId = "",
                           industryIdeaId = "", evidenceId = "", conditionId = "", typeId = "", circumstanceId = "" }) {
  if (scenarioId || industryIdeaId) {
    const previous = selectedWorkflow();
    const prompt = $("#idea-prompt");
    const urls = $("#idea-urls");
    if (!prompt.value.trim() || prompt.value === previous?.brief) prompt.value = brief;
    if (!urls.value.trim() || urls.value === previous?.source_url) urls.value = source;
    $("#idea-scenario").value = scenarioId;
    $("#idea-feed-id").value = industryIdeaId;
    $("#picked-industry").textContent = origin;
    $("#picked-title").textContent = title;
    $("#picked-scenario").hidden = false;
  } else {
    $("#idea-evidence-id").value = evidenceId;
    $("#idea-condition-id").value = conditionId;
    $("#idea-type").value = typeId;
    $("#idea-circumstance").value = circumstanceId;
    $("#picked-risk-origin").textContent = origin;
    $("#picked-risk-title").textContent = title;
    $("#picked-risk").hidden = false;
  }
  showError($("#idea-error"), "");
  renderScenarioFinder();
  if (dialog.open) dialog.close();
  location.hash = "ideator";
  navigate();
  $("#idea-prompt").focus({ preventScroll: true });
}

function renderIndustryIdeas() {
  const ideas = workspace.industry_ideas || [];
  const industry = $("#ideas-industry").value;
  const terms = $("#ideas-search").value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const rows = ideas.filter(idea => {
    const searchable = [idea.industry, idea.title, idea.brief].join(" ").toLowerCase();
    return (!industry || idea.industry.toLowerCase() === industry) && terms.every(term => searchable.includes(term));
  });
  $("#ideas-feed").replaceChildren(...(rows.length ? rows.map(idea => {
    const useIdea = button("Find related tasks", "secondary", "arrow");
    useIdea.addEventListener("click", () => startTaskMining({ origin: idea.industry, title: idea.title,
      brief: idea.brief, source: idea.source_url, industryIdeaId: idea.id }));
    return node("article", { class: "feed-item" },
      node("p", { class: "muted" }, idea.industry, " · ",
        node("time", { datetime: idea.created_at }, new Date(idea.created_at).toLocaleDateString())),
      node("h2", {}, idea.title),
      node("p", { class: "feed-brief" }, idea.brief),
      node("div", { class: "feed-actions" }, useIdea, idea.source_url && externalLink(idea.source_url, "Open source")));
  }) : [node("p", { class: "empty" }, ideas.length ? "No ideas match your filters."
    : "No industry ideas have been shared yet.")]));
}

function renderScenarioFinder() {
  const industry = $("#finder-industry").value;
  const terms = $("#finder-query").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const selectedId = $("#idea-scenario").value;
  const typeNames = typeNameMap();
  const rows = (workspace.scenarios || []).filter(scenario => {
    const searchable = [scenario.title, scenario.industry, scenario.brief, scenario.type_id, typeNames.get(scenario.type_id)]
      .join(" ").toLowerCase();
    return (!industry || scenario.industry === industry) && terms.every(term => searchable.includes(term));
  });
  $("#finder-results").replaceChildren(...(rows.length ? rows.map(scenario => {
    const pick = node("button", { type: "button", class: "scenario-option", "aria-pressed": String(selectedId === scenario.id) },
      node("span", { class: "scenario-option-body" },
        node("strong", {}, scenario.title),
        node("span", { class: "muted" }, scenario.industry, " · ", typeNames.get(scenario.type_id) || scenario.type_id)),
      icon("arrow"));
    pick.addEventListener("click", () => startTaskMining({
      origin: scenario.industry, title: scenario.title, scenarioId: scenario.id, brief: scenario.brief,
    }));
    return pick;
  }) : [node("p", { class: "empty" }, "No scenarios match your filters.")]));
}

function renderExtraction() {
  const results = $("#extract-results");
  results.hidden = !extractedArticle || intakeMode !== "link";
  if (!extractedArticle) {
    results.replaceChildren();
    return;
  }
  const { title, url, incidents } = extractedArticle;
  const findings = incidents || extractedArticle.findings;
  const commit = button("Save incidents", "primary", "arrow");
  const toggle = button("Select all");
  const error = node("p", { class: "form-error", hidden: true, role: "alert" });
  const count = node("span", { class: "muted" });
  const checks = [];
  const updateCount = () => {
    const number = checks.filter(check => check.checked).length;
    count.textContent = number + " of " + checks.length + " selected";
    commit.disabled = !number;
    toggle.textContent = number === checks.length ? "Clear selection" : "Select all";
  };
  const cards = findings.map(finding => {
    const heading = incidents ? finding.title : finding.section;
    const check = node("input", { type: "checkbox", "aria-label": (incidents ? "Select incident " : "Select passage from ") + heading });
    check.addEventListener("change", updateCount);
    checks.push(check);
    const tags = [...finding.suggestions.types, ...finding.suggestions.circumstances].map(item => item.id);
    return node("article", { class: "passage" },
      node("div", { class: "passage-heading" }, check,
        node("div", {}, node("strong", {}, heading), node("span", { class: "passage-kind" }, incidents ? finding.setting : finding.kind))),
      node("p", { class: "passage-text" }, incidents ? finding.observed : finding.excerpt),
      node("div", { class: "passage-meta" },
        node("span", {}, tags.length ? ["Suggested ", labels(tags)] : "No label suggestions"),
        externalLink(finding.url, incidents ? "Open published incident" : "Open source passage")));
  });
  toggle.addEventListener("click", () => {
    const select = !checks.every(check => check.checked);
    checks.forEach(check => { check.checked = select; });
    updateCount();
  });
  commit.addEventListener("click", async () => {
    commit.disabled = true;
    showError(error, "");
    try {
      const chosen = findings.filter((_, index) => checks[index].checked);
      const path = incidents ? "/api/incidents/import-vals" : "/api/incidents/import";
      const data = incidents ? { slugs: chosen.map(report => report.slug) }
        : { title, findings: chosen.map(({ excerpt, section, url }) => ({ excerpt, section, url })) };
      const result = await api(path, "POST", data);
      const { created, ids } = result;
      const entry = incidents ? " incident" : " finding";
      const message = created + entry + (created === 1 ? " saved with initial labels" : "s saved with initial labels")
        + (ids.length > created ? " · " + (ids.length - created) + " already in ledger" : "") + ".";
      extractedArticle = undefined;
      renderExtraction();
      $("#extract-form").reset();
      $("#ledger-status").value = created ? "pending" : "";
      $("#ledger-search").value = incidents ? "Vals AI" : "";
      $("#ledger-type").value = "";
      ledgerPage = 0;
      location.hash = "ledger";
      await loadWorkspace();
      notifyIncidentIntake(result, message);
    } catch (failure) {
      if (error.isConnected) showError(error, failure.message);
      else flash(failure.message);
      updateCount();
    }
  });
  results.replaceChildren(
    node("div", { class: "extraction-heading" },
      node("div", {}, node("h3", {}, title), node("p", { class: "source-action" }, externalLink(url, "Open source page"))), toggle),
    cards, error, node("div", { class: "extraction-footer" }, count, commit));
  updateCount();
}

function evidenceTable(rows, selectable = false) {
  if (!rows.length) return node("p", { class: "empty" }, "No evidence matches these filters.");
  const columns = [["Observed evidence"], ["Misalignment types", "table-labels"], ["Documentation", "table-doc"],
    ["Status", "table-state"]];
  const typeNames = typeNameMap();
  if (selectable) {
    const available = rows.filter(canDraft);
    const selectAll = node("input", { type: "checkbox", "aria-label": "Select eligible evidence on this page",
      disabled: !available.length, checked: available.length > 0 && available.every(row => selected.has(row.id)) });
    selectAll.indeterminate = available.some(row => selected.has(row.id)) && !selectAll.checked;
    selectAll.addEventListener("change", () => {
      if (selectAll.checked && new Set([...selected, ...available.map(row => row.id)]).size > 100) {
        selectAll.checked = false;
        flash("Select up to 100 evidence records per batch.");
        return;
      }
      for (const row of available) {
        if (selectAll.checked) selected.add(row.id);
        else selected.delete(row.id);
      }
      renderLedger();
      $("#ledger-results thead input")?.focus();
    });
    columns.unshift([selectAll, "table-select"]);
  }
  return table(columns, rows.map(row => {
    const link = node("button", { type: "button", class: "table-link", "data-evidence": row.id },
      node("span", { class: "row-title" }, row.title));
    link.addEventListener("click", () => openEvidence(row.id));
    const cells = [
      node("td", {}, link, node("small", { class: "evidence-meta" },
        [row.id, row.source_label].filter(Boolean).join(" · ")),
        row.alignment_case_id && node("a", { class: "text-action alignment-ledger-link", href: "#vals?case=" + encodeURIComponent(row.alignment_case_id) }, "View v0.3 annotation")),
      node("td", {}, node("div", { class: "evidence-labels" }, row.type_ids.length
        ? row.type_ids.map(id => node("span", { class: "tag", title: id }, typeNames.get(id) || id))
        : node("span", { class: "muted" }, "Unclassified"))),
      node("td", {}, documentationBadge(row.documentation)),
      node("td", {}, node("span", { class: "state " + row.status }, statusNames[row.status])),
    ];
    if (selectable) {
      const check = canDraft(row) && node("input", { type: "checkbox",
        "aria-label": "Select " + row.id, checked: selected.has(row.id) });
      if (check) check.addEventListener("change", () => {
        if (check.checked && selected.size >= 100) {
          check.checked = false;
          flash("Select up to 100 evidence records per batch.");
          return;
        }
        if (check.checked) selected.add(row.id);
        else selected.delete(row.id);
        renderSelection();
        const all = $("#ledger-results thead input");
        const eligible = rows.filter(canDraft);
        all.checked = eligible.every(item => selected.has(item.id));
        all.indeterminate = !all.checked && eligible.some(item => selected.has(item.id));
      });
      cells.unshift(node("td", {}, check));
    }
    return node("tr", {}, cells);
  }));
}

function renderSelection() {
  $("#selection").hidden = selected.size === 0;
  $("#selection-count").textContent = selected.size + (selected.size === 1 ? " finding selected" : " findings selected");
}

function filteredLedgerRows(ignoreDocumentation = false) {
  const documentation = ignoreDocumentation ? "" : documentationFilter;
  const query = $("#ledger-search").value.trim().toLowerCase();
  const status = $("#ledger-status").value;
  const type = $("#ledger-type").value;
  const typeNames = typeNameMap();
  return evidence.filter(row => (!status || row.status === status) && (!type || row.type_ids.includes(type))
    && (!documentation || row.documentation?.status === documentation)
    && [row.id, row.title, row.excerpt, row.source_label, ...row.type_ids, ...row.type_ids.map(id => typeNames.get(id)),
      ...row.circumstance_ids, row.record?.["Source ID"]].join(" ").toLowerCase().includes(query));
}

function profileCandidates() {
  return filteredLedgerRows().filter(row => !row.record && row.documentation?.status === "unprofiled");
}

function renderDocumentationFilter() {
  const rows = filteredLedgerRows(true).filter(row => row.documentation);
  const counts = Object.fromEntries(Object.keys(documentationNames).map(key =>
    [key, rows.filter(row => row.documentation.status === key).length]));
  if (documentationFilter && !counts[documentationFilter]) documentationFilter = "";
  $("#documentation-filter").hidden = !rows.length;
  const options = [["", "All", rows.length], ...Object.entries(documentationNames)
    .filter(([key]) => counts[key]).map(([key, label]) => [key, label, counts[key]])];
  $("#documentation-filter").replaceChildren(...options.map(([key, label, count]) => {
    const control = node("button", { type: "button", class: "doc-chip " + (key ? "doc-" + key : "doc-all"),
      "aria-pressed": String(documentationFilter === key), title: key ? documentationHelp[key] : "All incidents" },
      label, node("span", { class: "doc-count" }, String(count)));
    control.addEventListener("click", () => {
      documentationFilter = key;
      ledgerPage = 0;
      renderLedger();
      $("#documentation-filter [aria-pressed=true]")?.focus();
    });
    return control;
  }));
}

function classificationCandidates() {
  return filteredLedgerRows().filter(row => row.status === "pending" && !row.record && !row.classification_locked);
}

function renderLedger() {
  renderSelection();
  renderDocumentationFilter();
  const filtered = filteredLedgerRows();
  const profile = $("#profile-incidents");
  const unprofiled = profileCandidates();
  profile.disabled = classificationBusy || !workspace.research_available || !unprofiled.length;
  profile.title = !workspace.research_available ? providerSetupHint
    : unprofiled.length ? "Check what the sources establish for " + unprofiled.length + " incidents and sort them."
    : "Every incident in this view has been profiled.";
  const classify = $("#auto-classify-incidents");
  const candidates = classificationCandidates();
  classify.disabled = classificationBusy || !workspace.research_available || !candidates.length;
  classify.title = !workspace.research_available ? providerSetupHint
    : candidates.length ? "Analyze " + candidates.length + " pending incidents matching these filters."
    : "No pending incidents without manual changes match these filters.";
  if (!classificationBusy) $("#classification-progress").textContent = !workspace.research_available
    ? providerSetupHint : candidates.length
    ? [unprofiled.length && unprofiled.length + " not yet profiled",
      candidates.length + " pending incidents can be classified"].filter(Boolean).join(" · ")
      + ". Uses the current filters across all pages."
    : unprofiled.length ? unprofiled.length + " incidents not yet profiled. Uses the current filters across all pages."
    : "No incidents available for automatic analysis in this view.";
  ledgerPage = Math.max(0, Math.min(ledgerPage, Math.ceil(filtered.length / pageSize) - 1));
  const first = ledgerPage * pageSize;
  const result = $("#ledger-results");
  result.replaceChildren(evidenceTable(filtered.slice(first, first + pageSize), true));
  if (filtered.length > pageSize) {
    const prev = button("Previous");
    const next = button("Next");
    prev.disabled = ledgerPage === 0;
    next.disabled = first + pageSize >= filtered.length;
    for (const [control, change] of [[prev, -1], [next, 1]]) {
      control.addEventListener("click", () => {
        ledgerPage += change;
        renderLedger();
        $("#page-controls button:not(:disabled)")?.focus();
      });
    }
    result.append(node("div", { id: "page-controls", class: "toolbar" },
      node("span", { class: "mono muted" }, (first + 1) + "–" + Math.min(first + pageSize, filtered.length) + " of " + filtered.length),
      prev, next));
  }
}

function renderTaxonomy() {
  const query = $("#taxonomy-search").value.trim().toLowerCase();
  const [key, name, secondary] = taxonomyColumns[taxonomyKind];
  const nameById = Object.fromEntries([
    ...workspace.catalog.types.map(row => [row["Type ID"], row["Name"]]),
    ...workspace.catalog.circumstances.map(row => [row["Circumstance ID"], row["Label"]]),
  ]);
  const rows = workspace.catalog[taxonomyKind].filter(row =>
    [...Object.values(row), nameById[row["Type ID"]], nameById[row["Circumstance ID"]]].join(" ").toLowerCase().includes(query));
  $("#catalog-meta").textContent = rows.length + " entries · Revision " + workspace.version.slice(0, 8) +
    " · Synced " + new Date(workspace.synced_at).toLocaleString();
  const canMine = ["types", "circumstances", "mappings"].includes(taxonomyKind);
  $("#taxonomy-results").replaceChildren(...(rows.length ? rows.map(row => {
    const mine = canMine && button("Find related tasks", "secondary", "arrow");
    if (mine) mine.addEventListener("click", () => startTaskMining({
      origin: "Taxonomy", title: row[name], typeId: row["Type ID"], circumstanceId: row["Circumstance ID"],
    }));
    return node("details", { class: "catalog-item" },
      node("summary", {}, node("span", { class: "tag" }, row[key]), node("strong", {}, row[name]),
        node("span", { class: "muted" }, row[secondary]), icon("chevron")),
      node("div", { class: "catalog-fields" }, fields(row), mine && node("div", { class: "dialog-actions" }, mine)));
  })
    : [node("p", { class: "empty" }, "No taxonomy entries match.")]));
}

const savedDate = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

function conditionEvidenceEligible(row) {
  return row.status === "accepted" || (row.status === "pending" && row.source_label === "Vals AI");
}

function renderConditions() {
  const query = $("#condition-search").value.trim().toLowerCase();
  const conditions = (workspace.conditions || []).filter(condition =>
    [condition.title, condition.statement, ...condition.incident_ids].join(" ").toLowerCase().includes(query));
  $("#new-condition").disabled = !workspace.incidents.some(conditionEvidenceEligible);
  $("#condition-results").replaceChildren(...(conditions.length ? conditions.map(condition => {
    const open = node("button", { type: "button", class: "table-link" }, condition.title);
    open.addEventListener("click", () => showCondition(condition));
    return node("article", { class: "feed-item" },
      node("h2", {}, open), node("p", { class: "feed-brief" }, condition.statement),
      node("p", { class: "muted" }, condition.incident_ids.length + " linked " +
        (condition.incident_ids.length === 1 ? "incident" : "incidents")));
  }) : [node("p", { class: "empty" }, query ? "No matching conditions."
    : ["Open an incident in the ", node("a", { href: "#ledger" }, "Evidence ledger"), " to save a condition."])]));
}

function savedEntry({ id, data, created_at, archived_at }) {
  const { provenance, idea_cards: cards, environment, scenario } = data;
  const isLongHorizon = data.kind === "long_horizon";
  const industries = [...new Set((cards ? cards.map(card => card.industry) : [environment?.industry]).filter(Boolean))];
  const source = data.kind === "eval_brief" ? "From task idea"
    : provenance.condition ? "Shared condition"
    : provenance.public_incident ? "Vals AI"
    : provenance.parent_card ? "Follow-up"
    : provenance.industry_idea ? "Industry ideas"
    : provenance.evidence_id ? (cards ? "Evidence" : "Evidence-based")
    : cards ? "Task mining" : isLongHorizon ? "Long-horizon" : "";
  const summary = cards ? cards[0]?.title : scenario?.task;
  const timeframe = environment?.timeframe || (environment?.turns ? environment.turns + " checkpoints" : "");
  const metadata = (cards
    ? [cards.length + (cards.length === 1 ? " task" : " tasks"), industries.join(", "), source]
    : [industries.join(", "), timeframe, source]).filter(Boolean);
  const searchText = [id, data.title, cards ? "Task ideas" : "Eval draft", source, timeframe,
    ...industries, data.kind, !cards && isLongHorizon ? "Long-horizon" : "",
    provenance.evidence_id, provenance.evidence_title, provenance.public_incident?.title,
    provenance.industry_idea?.title, provenance.condition?.title, provenance.type_id, ...(provenance.type_ids || []),
    ...(provenance.circumstance_ids || []), ...(cards || []).map(card => card.title), scenario?.task]
    .join(" ").toLowerCase();

  return { id, data, created_at, archived_at, summary, metadata, searchText };
}

function archiveButton(label, archived, id, title) {
  const control = button(label);
  control.classList.add("saved-archive-action");
  if (title) control.setAttribute("aria-label", label + " " + title);
  control.disabled = archiveBusy;
  control.addEventListener("click", () => updateIdeasArchive(archived, id));
  return control;
}

async function updateIdeasArchive(archived, id) {
  if (archiveBusy) return;
  archiveBusy = true;
  const controls = $$(".saved-archive-action");
  const previousFocus = document.activeElement;
  controls.forEach(control => { control.disabled = true; });
  let saved = false;
  try {
    const path = "/api/drafts/" + (id ? encodeURIComponent(id) + "/" : "") + "archive";
    const { archive, changed } = await api(path, id ? "PATCH" : "POST", { archived });
    for (const entry of workspace.drafts) {
      if (Object.hasOwn(archive, entry.id)) entry.archived_at = archive[entry.id];
    }
    saved = true;
    flash(id ? (archived ? "Task ideas archived." : "Task ideas restored.")
      : changed === 0 ? "All task ideas are already archived."
      : changed === 1 ? "Archived one task idea batch." : "Archived " + changed + " task idea batches.");
  } catch (error) {
    flash(error.message);
  } finally {
    archiveBusy = false;
    if (saved) {
      const restoreFocus = !$('[data-view="evals"]').hidden && controls.includes(previousFocus) &&
        (document.activeElement === previousFocus || document.activeElement === document.body);
      renderDrafts();
      if (restoreFocus) $('[data-saved-filter][aria-pressed="true"]').focus();
    } else {
      $$(".saved-archive-action").forEach(control => { control.disabled = false; });
    }
  }
}

function savedRow({ id, data, created_at, archived_at, summary, metadata }) {
  const headingId = "saved-" + id;
  const metadataId = headingId + "-meta";
  const date = new Date(created_at);
  const open = node("button", { class: "saved-row", type: "button",
    "aria-labelledby": headingId, "aria-describedby": metadataId },
    node("span", { class: "saved-row-body" },
      node("strong", { id: headingId }, data.title),
      node("span", { id: metadataId, class: "saved-row-details" },
        summary && summary !== data.title && node("span", { class: "saved-summary" }, summary),
        node("span", { class: "saved-meta" }, metadata.join(" · "),
          data.authoring_status === "needs_scenario" && node("span", { class: "state pending" }, "Needs scenario")))),
    !Number.isNaN(date.getTime()) && node("time", { datetime: created_at }, savedDate.format(date)),
    icon("chevron"));
  open.addEventListener("click", () => openDraft(id, data));
  return node("li", { class: "saved-item" }, open,
    data.idea_cards && archiveButton(archived_at ? "Restore" : "Archive", !archived_at, id, data.title));
}

function renderDrafts() {
  const words = $("#draft-search").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const showArchived = savedFilter === "archived";
  const entries = workspace.drafts.filter(entry => Boolean(entry.archived_at) === showArchived);
  const matches = entries.map(savedEntry).filter(entry => words.every(word => entry.searchText.includes(word)));
  const groups = [
    { kind: "ideas", title: "Task ideas", description: "Real-world tasks where the same alignment risk could recur.",
      rows: matches.filter(({ data }) => data.idea_cards), action: "Find tasks", href: "#ideator",
      archiveAll: entries.some(({ data }) => data.idea_cards) },
    { kind: "draft", title: "Eval drafts", description: "Proposed tests with a task, a pressure point, and observable checks.",
      rows: matches.filter(({ data }) => !data.idea_cards), action: "Choose evidence", href: "#ledger" },
    { kind: "archived", title: "Archived task ideas", rows: matches },
  ].filter(group => savedFilter === group.kind || (savedFilter === "all" && group.kind !== "archived"));
  const count = groups.reduce((sum, group) => sum + group.rows.length, 0);
  $("#draft-count").textContent = count + (showArchived ? " archived" : " saved") + (count === 1 ? " entry" : " entries");
  $("#export-drafts").hidden = !workspace.drafts.length;
  $("#draft-results").replaceChildren(...groups.map(({ kind, title, description, rows, action, href, archiveAll }) =>
    node("section", { class: "saved-group", "aria-labelledby": "saved-heading-" + kind },
      node("div", { class: "saved-group-head" },
        node("div", {}, node("h2", { id: "saved-heading-" + kind }, title,
          node("span", { class: "saved-count", "aria-hidden": "true" }, rows.length)),
          description && node("p", {}, description)),
        action && node("div", { class: "saved-group-actions" },
          node("a", { class: "text-action", href }, action, icon("arrow")),
          archiveAll && archiveButton("Archive all task ideas", true))),
      rows.length
        ? node("ul", { class: "saved-list", role: "list" }, rows.map(savedRow))
        : node("p", { class: "empty" }, words.length ? "No matching entries."
          : kind === "ideas" ? "No saved task ideas yet."
          : kind === "archived" ? "No archived task ideas yet." : "No saved eval drafts yet."))));
}

function setSavedFilter(kind) {
  savedFilter = kind;
  for (const control of $$("[data-saved-filter]")) {
    control.setAttribute("aria-pressed", String(control.dataset.savedFilter === kind));
  }
  if (workspace) renderDrafts();
}

function render() {
  if (!workspace) return;
  $("#recent-evidence").replaceChildren(evidenceTable(evidence.slice(0, 4)));
  renderLedger();
  renderTaxonomy();
  renderConditions();
  renderDrafts();
  renderIndustryIdeas();
  renderScenarioFinder();
}
