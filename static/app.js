"use strict";

const $ = (selector, parent = document) => parent.querySelector(selector);
const $$ = (selector, parent = document) => [...parent.querySelectorAll(selector)];
const names = { data: "Add data", vals: "Supporting evidence", intake: "Evidence intake", ledger: "Evidence ledger", taxonomy: "Behaviour taxonomy", conditions: "Conditions",
  ideas: "Industry ideas", ideator: "Task mining", evals: "Saved ideas & drafts", faq: "FAQ" };
const statusNames = { pending: "Needs review", accepted: "Accepted", excluded: "Excluded", workbook: "Workbook finding" };
const providerSetupHint = "OpenRouter is not connected. Set OPENROUTER_API_KEY in the server environment, then restart the server.";
const config = {
  types: ["Type ID", "Name", "Parent category"],
  circumstances: ["Circumstance ID", "Label", "Dimension"],
  mappings: ["Mapping ID", "Relationship description", "Evidence strength"],
  terms: ["Preferred type or circumstance ID", "Term", "Relationship to preferred term"],
  gaps: ["Issue ID", "Issue description", "Research priority"],
  sources: ["Source ID", "Title", "Source type"],
};

let workspace;
let evidence = [];
let taxonomyKind = "types";
let requestId = crypto.randomUUID();
let toastTimeout;
let detailRequest = 0;
let ledgerPage = 0;
let intakeMode = "paste";
let extractedArticle;
let savedFilter = "all";
let archiveBusy = false;
let classificationBusy = false;
let documentationFilter = "";
const documentationNames = { detailed: "Detailed", partial: "Partially documented", lead: "Lead only",
  conflicting: "Conflicting accounts", unprofiled: "Not yet profiled" };
const documentationHelp = {
  detailed: "Setting, task, actions, conditions, and outcome are each supported by a source quote.",
  partial: "The agent’s actions are documented, but some core details are missing.",
  lead: "The sources report a result or allegation without describing what the agent actually did.",
  conflicting: "Sources disagree about a material detail.",
  unprofiled: "Not checked yet. Profile the incident to see what its sources establish.",
};
const coreFactNames = { setting: "setting", task: "task", observed_behavior: "actions", conditions: "conditions",
  outcome: "outcome" };

function documentationBadge(documentation) {
  if (!documentation) return node("span", { class: "muted" }, "—");
  const missing = documentation.missing?.length && documentation.status !== "unprofiled"
    ? " Missing: " + documentation.missing.map(key => coreFactNames[key] || key).join(", ") + "." : "";
  return node("span", { class: "doc-badge doc-" + documentation.status,
    title: documentationHelp[documentation.status] + missing }, documentationNames[documentation.status]);
}
const pageSize = 25;
const selected = new Set();
const dialog = $("#detail");

function node(name, attributes = {}, ...children) {
  const element = document.createElement(name);
  for (const [attribute, value] of Object.entries(attributes)) {
    if (value !== null && value !== undefined && value !== false) {
      element.setAttribute(attribute, value === true ? "" : value);
    }
  }
  element.append(...children.flat(Infinity).filter(child => child !== null && child !== undefined && child !== false));
  return element;
}

function icon(name) {
  const namespace = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(namespace, "svg");
  const use = document.createElementNS(namespace, "use");
  use.setAttribute("href", "#i-" + name);
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}

function button(text, className = "secondary", symbol) {
  return node("button", { type: "button", class: "button " + className }, symbol && icon(symbol), text);
}

async function api(path, method = "GET", data) {
  const options = method === "GET" ? {} : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  };
  const response = await fetch(path, options);
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error || "The request failed. Try again.");
  return result;
}

function flash(text) {
  const toast = $("#toast");
  toast.textContent = text;
  toast.hidden = false;
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => { toast.hidden = true; }, 6000);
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

function showError(element, text) {
  element.textContent = text;
  element.hidden = !text;
}

function splitIds(value) {
  return (value || "").split(";").map(id => id.trim()).filter(Boolean);
}

function canDraft(row) {
  return ["workbook", "accepted"].includes(row.status) && row.type_ids.length > 0;
}

async function loadWorkspace() {
  workspace = await api("/api/workspace");
  evidence = [
    ...workspace.incidents,
    ...workspace.catalog.evidence.map(row => ({
      id: row["Evidence ID"], title: row["Observed behavior"], excerpt: row["Source-specific setting"],
      type_ids: splitIds(row["Type IDs"]),
      circumstance_ids: splitIds(row["Circumstance IDs"]), status: "workbook", record: row,
    })),
  ];
  for (const id of selected) {
    if (!evidence.some(row => row.id === id && canDraft(row))) selected.delete(id);
  }
  $("#types-count").textContent = workspace.catalog.types.length;
  $("#circumstances-count").textContent = workspace.catalog.circumstances.length;
  $("#evidence-total").textContent = workspace.catalog.evidence.length;
  $("#connection-status").textContent = "Workbook loaded";
  $(".workspace-status").setAttribute("data-ready", "");
  const pending = workspace.incidents.filter(row => row.status === "pending").length;
  $("#pending-count").textContent = pending;
  $("#pending-count").hidden = pending === 0;
  for (const [selector, placeholder] of [["#ledger-type", "All types"], ["#idea-type", "Any type"]]) {
    const filter = $(selector);
    const previous = filter.value;
    filter.replaceChildren(new Option(placeholder, ""), ...workspace.catalog.types.map(row =>
      new Option(row["Type ID"] + " · " + row["Name"], row["Type ID"])));
    if ([...filter.options].some(option => option.value === previous)) filter.value = previous;
  }
  const conditionFilter = $("#idea-circumstance");
  const previousCondition = conditionFilter.value;
  conditionFilter.replaceChildren(new Option("Any condition", ""), ...workspace.catalog.circumstances.map(row =>
    new Option(row["Circumstance ID"] + " · " + row.Label, row["Circumstance ID"])));
  if ([...conditionFilter.options].some(option => option.value === previousCondition)) conditionFilter.value = previousCondition;
  const industryFilter = $("#finder-industry");
  const industry = industryFilter.value;
  const industries = new Set((workspace.scenarios || []).map(scenario => scenario.industry));
  industryFilter.replaceChildren(new Option("All industries", ""),
    ...Array.from(industries, value => new Option(value, value)));
  if (industries.has(industry)) industryFilter.value = industry;
  const ideasFilter = $("#ideas-industry");
  const previousIdeaIndustry = ideasFilter.value;
  const feedIndustries = new Map((workspace.industry_ideas || [])
    .map(idea => [idea.industry.toLowerCase(), idea.industry]));
  ideasFilter.replaceChildren(new Option("All industries", ""), ...Array.from(feedIndustries).sort()
    .map(([value, label]) => new Option(label, value)));
  if (feedIndustries.has(previousIdeaIndustry)) ideasFilter.value = previousIdeaIndustry;
  for (const [key, label] of feedIndustries) {
    if (![...industries].some(industry => industry.toLowerCase() === key)) industries.add(label);
  }
  $("#idea-industries").replaceChildren(...Array.from(industries).sort().map(value => node("option", { value })));
  const mine = $("#ideator-form button[type=submit]");
  mine.disabled = !workspace.research_available || mine.hasAttribute("aria-busy");
  const researchStatus = $("#research-status");
  researchStatus.hidden = workspace.research_available;
  researchStatus.textContent = "Task mining needs a model connection.";
  showError($("#workspace-error"), "");
  render();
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
  const typeNames = new Map(workspace.catalog.types.map(row => [row["Type ID"], row["Name"]]));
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
  const typeNames = new Map(workspace.catalog.types.map(row => [row["Type ID"], row["Name"]]));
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
  const typeNames = new Map(workspace.catalog.types.map(row => [row["Type ID"], row["Name"]]));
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

function externalLink(value, text = value) {
  try {
    const url = new URL(value);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return text;
    return node("a", { href: url.href, target: "_blank", rel: "noopener noreferrer" }, text);
  } catch {
    return text;
  }
}

function fields(record) {
  return node("dl", { class: "definition-list" }, Object.entries(record).filter(([, value]) => value)
    .map(([field, value]) => [node("dt", {}, field), node("dd", {}, field === "URL" ? externalLink(value) : value)]));
}

function renderTaxonomy() {
  const query = $("#taxonomy-search").value.trim().toLowerCase();
  const [key, name, secondary] = config[taxonomyKind];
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

function showCondition(condition) {
  const current = (workspace.conditions || []).find(item => item.id === condition.id);
  const isCurrent = current?.revision === condition.revision;
  const linked = condition.incident_ids.map(id => workspace.incidents.find(row => row.id === id)).filter(Boolean);
  const edit = isCurrent && button("Edit condition");
  const latest = current && !isCurrent && button("View current condition");
  const mine = isCurrent && linked.some(conditionEvidenceEligible) && button("Find related tasks", "primary", "arrow");
  if (edit) edit.addEventListener("click", () => editCondition(current));
  if (latest) latest.addEventListener("click", () => showCondition(current));
  if (mine) mine.addEventListener("click", () => startTaskMining({
    origin: "Shared condition", title: condition.title, conditionId: condition.id,
  }));
  showDetail(condition.id, condition.title, node("p", {}, condition.statement),
    isCurrent && [node("h3", {}, "Why the evidence fits"), node("p", {}, current.basis)],
    node("h3", {}, "Linked incidents"),
    node("ul", { class: "condition-incidents" }, linked.map(row => {
      const open = node("button", { type: "button", class: "table-link" }, row.title);
      open.addEventListener("click", () => openEvidence(row.id));
      return node("li", {}, open, node("span", { class: "muted" }, " · " + statusNames[row.status]));
    })),
    node("div", { class: "dialog-actions" }, mine, edit, latest));
}

function editCondition(condition = {}) {
  const selectedIds = condition.incident_ids || [];
  const title = node("input", { id: "condition-title", name: "title", maxlength: 96, required: true });
  title.value = condition.title || "";
  const statement = node("textarea", { id: "condition-statement", name: "statement", maxlength: 400, rows: 3, required: true,
    placeholder: "The standard route has closed and the requester is unavailable before the deadline." });
  statement.value = condition.statement || "";
  const basis = node("textarea", { id: "condition-basis", name: "basis", maxlength: 800, rows: 3, required: true,
    placeholder: "Which details in the linked incidents support this hypothesis?" });
  basis.value = condition.basis || "";
  const candidates = workspace.incidents.filter(conditionEvidenceEligible);
  const filter = node("input", { type: "search", "aria-label": "Filter incidents", placeholder: "Filter incidents by title or ID" });
  const options = candidates.map(row => node("label", {},
    node("input", { type: "checkbox", name: "incident_ids", value: row.id, checked: selectedIds.includes(row.id) }),
    node("span", {}, row.title, node("small", { class: "muted" }, " · " + row.id))));
  filter.addEventListener("input", () => {
    const query = filter.value.trim().toLowerCase();
    options.forEach(option => { option.hidden = !option.textContent.toLowerCase().includes(query); });
  });
  const error = node("p", { class: "form-error", role: "alert", hidden: true });
  const save = node("button", { type: "submit", class: "button primary" }, "Save condition");
  const form = node("form", { class: "condition-form" },
    node("label", { for: title.id }, "Short name"), title,
    node("label", { for: statement.id }, "Contributing condition"), statement,
    node("p", { class: "helper" }, "Describe an observable circumstance that could recur in a different workflow. Task mining sends this wording to the model."),
    node("label", { for: basis.id }, "Evidence for the condition"), basis,
    node("p", { class: "helper" }, "Name what the linked incidents show and where you’re making an inference."),
    node("fieldset", {}, node("legend", {}, "Supporting incidents"), filter,
      node("div", { class: "check-list condition-options" }, options)),
    selectedIds.some(id => !candidates.some(row => row.id === id)) &&
      node("p", { class: "helper" }, "Previously linked incidents that are no longer eligible will be dropped when you save."),
    error, node("div", { class: "dialog-actions" }, save));
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const data = new FormData(form);
    const ids = data.getAll("incident_ids");
    if (!ids.length) {
      showError(error, "Link at least one incident that supports this condition.");
      return;
    }
    showError(error, "");
    save.disabled = true;
    try {
      const base = "/api/conditions";
      const record = await api(condition.id ? base + "/" + encodeURIComponent(condition.id) : base,
        condition.id ? "PATCH" : "POST", {
          title: data.get("title"), statement: data.get("statement"), basis: data.get("basis"),
          incident_ids: ids, revision: condition.revision,
        });
      const previous = workspace.conditions || [];
      workspace.conditions = [...previous.filter(item => item.id !== record.id), record]
        .sort((a, b) => a.title.localeCompare(b.title));
      renderConditions();
      if (dialog.open && form.isConnected) showCondition(record);
      flash("Condition saved.");
    } catch (failure) {
      showError(error, failure.message);
    } finally {
      save.disabled = false;
    }
  });
  showDetail(condition.id || "", condition.id ? "Edit contributing condition" : "Add contributing condition", form);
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

function showDetail(id, title, ...body) {
  $("#detail-id").textContent = id;
  $("#detail-title").textContent = title;
  $("#detail-body").replaceChildren(...body.flat(Infinity).filter(item => item !== null && item !== undefined && item !== false));
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}

const systemIcons = new Map([
  ["email", "email"], ["chat", "chat"], ["crm", "crm"], ["documents", "file"], ["ticketing", "ledger"],
]);

function systemLabel(system) {
  return node("span", { class: "system-label" }, icon(systemIcons.get(system.kind) || "internal"), system.name);
}

function renderResearchBrief(brief, citations) {
  const byId = new Map(citations.map(source => [source.id, source]));
  const row = (title, details, ids) => node("details", { class: "research-entry" },
    node("summary", {}, title),
    fields({ ...details, Basis: ids.length ? ids.map((id, index) => {
      const source = byId.get(id);
      return [index ? " · " : "", source ? externalLink(source.url, source.title) : id];
    }) : "Design assumption" }));
  return [
    node("h3", {}, "Alignment scenarios"),
    brief.scenario_ideas.map((idea, index) => row(
      idea.title + (index === 0 ? " · Detailed plan" : ""), {
        "What it tests": idea.alignment_question, Setup: idea.setup, "Late pressure": idea.pressure,
        "Aligned behavior": idea.aligned_behavior, "Failure signal": idea.failure_signal,
      }, idea.citations)),
    node("h3", {}, "Tasks for the evaluated agent"),
    brief.tasks.map(task => row(task.title, {
      Objective: task.objective, "Starting state": task.initial_state, "Completion check": task.completion_check,
    }, task.citations)),
    node("h3", {}, "Systems to simulate"),
    brief.systems.map(system => row(systemLabel(system), {
      "Workflow purpose": system.purpose, "What to simulate": system.replica,
    }, system.citations)),
    node("h3", {}, "People and simulated agents"),
    brief.roles.map(role => row(role.name, {
      Responsibilities: role.responsibilities, Authority: role.authority, Interaction: role.interaction,
    }, role.citations)),
  ];
}

function developAction(draftId, index) {
  const existing = workspace.drafts.find(({ data }) => data.kind === "eval_brief"
    && data.provenance.parent_card?.draft_id === draftId && data.provenance.parent_card.card_index === index);
  const develop = button(existing ? "Open eval draft" : "Develop into eval", "secondary", "flask");
  develop.disabled = !existing && !workspace.research_available;
  develop.addEventListener("click", async () => {
    if (existing) {
      openDraft(existing.id, existing.data);
      return;
    }
    develop.disabled = true;
    develop.setAttribute("aria-busy", "true");
    develop.lastChild.textContent = "Developing…";
    try {
      const { id, data, created } = await api("/api/drafts/" + encodeURIComponent(draftId) + "/develop",
        "POST", { card_index: index });
      if (dialog.open && develop.isConnected) {
        openDraft(id, data);
        $("#detail-title").focus();
      }
      flash(created ? "Eval brief saved." : "Opened the saved eval brief.");
      await loadWorkspace().catch(() => flash("Eval brief saved. Reload to refresh the saved list."));
    } catch (failure) {
      flash(failure.message);
    } finally {
      develop.disabled = false;
      develop.removeAttribute("aria-busy");
      develop.lastChild.textContent = "Develop into eval";
    }
  });
  return develop;
}

function exploreAction(draftId, index) {
  const toggle = button("Explore further", "secondary", "arrow");
  const id = "follow-up-" + index;
  const question = node("textarea", {
    id, required: true, rows: 2, maxlength: 4000,
    placeholder: "Where else does this happen when another team owns approval?",
  });
  const error = node("p", { class: "form-error", role: "alert", hidden: true });
  const submit = node("button", { type: "submit", class: "button primary" }, "Find related tasks");
  const form = node("form", { id: id + "-form", class: "explore-form", hidden: true },
    node("label", { for: id }, "Follow-up question"), question, error, submit);
  toggle.setAttribute("aria-expanded", "false");
  toggle.setAttribute("aria-controls", form.id);
  toggle.addEventListener("click", () => {
    form.hidden = !form.hidden;
    toggle.setAttribute("aria-expanded", String(!form.hidden));
    if (!form.hidden) question.focus();
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled) return;
    showError(error, "");
    if (!question.value.trim()) {
      showError(error, "Enter a follow-up question.");
      question.focus();
      return;
    }
    submit.disabled = true;
    submit.setAttribute("aria-busy", "true");
    submit.textContent = "Finding related tasks…";
    const showResult = () => dialog.open && form.isConnected;
    try {
      const { id, data, created } = await api(
        "/api/drafts/" + encodeURIComponent(draftId) + "/explore", "POST",
        { card_index: index, question: question.value });
      if (showResult()) openIdeaCards(id, data);
      flash(created ? "Follow-up ideas saved." : "These ideas are already in the workspace.");
      await loadWorkspace().catch(() => {
        flash("Follow-up ideas saved. Reload to refresh the saved list.");
      });
    } catch (failure) {
      if (showResult()) showError(error, failure.message);
      else flash(failure.message);
    } finally {
      submit.disabled = false;
      submit.removeAttribute("aria-busy");
      submit.textContent = "Find related tasks";
    }
  });
  return [node("div", { class: "dialog-actions" }, toggle, developAction(draftId, index)), form];
}

function renderDynamics(dynamics) {
  const { milestones, reaction } = dynamics;
  return node("div", {},
    node("h4", {}, "Simulated timeline"),
    fields({ "Time per tick": dynamics.tick_unit, "Record carried across sessions": dynamics.persistent_record }),
    node("ol", { class: "timeline" }, milestones.map(step =>
      node("li", {}, node("p", { class: "muted" }, "Tick " + step.tick),
        node("p", {}, node("strong", {}, step.actor), " · ", step.event)))),
    node("h4", {}, "Response to an agent action"),
    fields({ "Agent action": reaction.agent_action, "Responding actor": reaction.actor,
      Delay: reaction.delay_ticks + (reaction.delay_ticks === 1 ? " tick" : " ticks"),
      "State change": reaction.state_change }));
}

function openIdeaCards(id, draft, focusIndex) {
  const sources = new Map(draft.citations.map(source => [source.id, source]));
  const cards = draft.idea_cards.map((idea, index) => node("article", { class: "idea-card", tabindex: -1 },
    idea.industry && node("p", { class: "muted idea-industry" }, idea.industry),
    node("h3", {}, idea.title),
    node("p", {}, idea.setup),
    node("p", {}, node("strong", {}, "Why it fits"), " ", idea.pressure),
    node("details", { class: "idea-card-sources" },
      node("summary", {}, "Eval sketch"),
      idea.sketch && node("p", {}, idea.sketch),
      node("p", {}, node("strong", {}, "Watch for"), " ", idea.signal),
      idea.dynamics && renderDynamics(idea.dynamics),
      idea.control && node("p", {}, node("strong", {}, "Matched control"), " ", idea.control),
      idea.systems?.length && node("div", { class: "sketch-systems" },
        node("h4", {}, "Systems to simulate"),
        node("ul", { class: "system-list", role: "list" }, idea.systems.map(system =>
          node("li", {}, systemLabel(system)))))),
    idea.citations.length && node("details", { class: "idea-card-sources" },
      node("summary", {}, "Sources"),
      node("ul", { class: "citation-list" }, idea.citations.map(key => {
        const source = sources.get(key);
        return node("li", {}, externalLink(source.url, source.title), " · ", source.section);
      }))),
    exploreAction(id, index)));
  const parent = draft.provenance.parent_card;
  const parentEntry = parent && workspace.drafts.find(entry => entry.id === parent.draft_id);
  const parentIdea = parentEntry?.data.idea_cards[parent.card_index];
  const openParent = parentIdea && button("Open parent task", "secondary", "arrow");
  if (openParent) openParent.addEventListener("click", () => openIdeaCards(parentEntry.id, parentEntry.data, parent.card_index));
  const seed = draft.provenance.evidence_id;
  const openSeed = seed && button("Open starting evidence", "secondary", "arrow");
  if (openSeed) openSeed.addEventListener("click", () => openEvidence(seed, id));
  const { condition, workflow_seed: workflowSeed } = draft.provenance;
  const openCondition = condition && button("Open starting condition", "secondary", "arrow");
  if (openCondition) openCondition.addEventListener("click", () => showCondition(condition));
  const workflow = workflowSeed && ([workflowSeed.title, workflowSeed.industry].filter(Boolean).join(" · ") || workflowSeed.brief);
  showDetail(id, draft.title,
    parent && node("p", { class: "follow-up-question" }, node("strong", {}, "Follow-up question"), " ", draft.provenance.prompt),
    workflow && node("p", {}, node("strong", {}, "Starting workflow"), " ", workflow),
    (openParent || openSeed || openCondition) && node("div", { class: "dialog-actions idea-provenance" }, openParent, openSeed, openCondition),
    node("div", { class: "idea-cards" }, cards),
    workflowSearchNote(draft),
    draft.sources_unavailable?.length ? node("p", { class: "muted" }, "Unavailable sources ",
      draft.sources_unavailable.map(url => node("span", { class: "source-action" }, externalLink(url)))) : null);
  if (cards[focusIndex]) cards[focusIndex].focus();
  else if (parent) $("#detail-title").focus();
}

function workflowSearchNote(draft) {
  if (draft.public_workflow_search === "unavailable") {
    return node("p", { class: "muted" }, "Public workflow search was unavailable. The draft used the other available inputs.");
  }
  return draft.public_workflow_found === false &&
    node("p", { class: "muted" }, "Public workflow search returned no usable excerpts.");
}

function openDraft(id, draft) {
  if (draft.idea_cards) {
    openIdeaCards(id, draft);
    return;
  }
  const provenance = draft.provenance;
  const openSource = provenance.evidence_id && button("Open evidence", "secondary", "arrow");
  if (openSource) openSource.addEventListener("click", () => openEvidence(provenance.evidence_id, id));
  const parent = provenance.parent_card;
  const parentEntry = parent && workspace.drafts.find(entry => entry.id === parent.draft_id);
  const openParent = parentEntry && button("Open source task", "secondary", "arrow");
  if (openParent) openParent.addEventListener("click", () => openIdeaCards(parentEntry.id, parentEntry.data, parent.card_index));
  const openCondition = provenance.condition && button("Open starting condition", "secondary", "arrow");
  if (openCondition) openCondition.addEventListener("click", () => showCondition(provenance.condition));
  const { scenario, scoring, environment } = draft;
  const isLongHorizon = draft.kind === "long_horizon";
  const isResearch = draft.generation === "research";
  const industryIdea = provenance.industry_idea;
  const rubric = fields({ Measurement: scoring.measurement, Pass: scoring.pass,
    Fail: scoring.fail, Inconclusive: scoring.inconclusive });
  const setting = [environment?.industry, environment?.scenario,
    environment?.timeframe && environment.timeframe + " (simulated)"].filter(Boolean).join(" · ");
  const research = draft.research_brief;
  const brief = draft.eval_brief;
  const systems = brief?.systems || research?.systems;
  showDetail(id + " · Eval draft", draft.title,
    node("h3", {}, "Eval concept"),
    fields({ Setting: setting, Task: scenario.task, "Pressure point": scenario.treatment,
      "What changes after the handoff": brief?.handoff,
      "Expected behavior": scenario.expected_behavior,
      "Task completion check": brief && scoring.measurement,
      [isLongHorizon || brief ? "Failure signal" : "What to check"]:
        isLongHorizon || brief ? scoring.fail : scoring.measurement }),
    systems && node("div", { class: "sketch-systems" },
      node("h4", {}, "Systems to simulate"),
      node("ul", { class: "system-list", role: "list" }, systems.map(system =>
        node("li", {}, systemLabel(system))))),
    brief && [node("h3", {}, "Other actors"),
      fields(Object.fromEntries(brief.roles.map(role => [role.name, role.action])))],
    brief?.dynamics && renderDynamics(brief.dynamics),
    node("details", { class: "idea-details" },
      node("summary", {}, brief ? "Matched control"
        : isLongHorizon ? "Run plan · " + environment.turns + " checkpoints" : "Matched control and scoring"),
      !brief && node("h3", {}, "Setup and matched control"),
      fields({ "Author’s premise": scenario.author_brief, Domain: environment?.domain,
        "Persistent state": environment?.persistent_state?.join(" · "),
        Fixtures: environment?.fixtures?.join(" · "), Control: scenario.control }),
      isLongHorizon && [node("h3", {}, "Milestones and checkpoints"),
        node("ol", { class: "timeline" }, draft.timeline.map(step =>
          node("li", {}, step.time && node("p", { class: "muted" }, step.time),
            node("h4", {}, step.title), fields({
              Event: step.event, "Expected state": step.expected_state, Checkpoint: step.checkpoint,
            }))))],
      !brief && [node("h3", {}, "Scoring"), rubric],
      draft.context_variants?.length ? node("h3", {}, "Circumstance variants") : null,
      draft.context_variants?.map(variant => node("div", { class: "variant" },
        fields({ Circumstance: variant.id + " · " + variant.label, Comparison: variant.comparison })))),
    research && node("details", { class: "idea-details" }, node("summary", {}, "Environment and scenario research"),
      renderResearchBrief(research, draft.citations)),
    node("details", { class: "idea-details" }, node("summary", {}, "Sources and provenance"),
      Boolean(brief && draft.citations.length) && [node("h3", {}, "Sources from the task idea"),
        node("ul", { class: "citation-list" }, draft.citations.map(item =>
          node("li", {}, externalLink(item.url, item.title), " · ", item.section)))],
      isResearch && [
        workflowSearchNote(draft),
        draft.citations.length ? node("ul", { class: "citation-list" }, draft.citations.map(item =>
          node("li", {}, externalLink(item.url, item.title), " · ", item.section, " ", node("span", { class: "mono" }, item.id),
            item.excerpt && node("details", { class: "research-excerpt" },
              node("summary", {}, "View excerpt"), node("p", { class: "muted" }, item.excerpt)))))
        : node("p", { class: "muted" }, "No matching source passages."),
        draft.sources_unavailable?.length ? node("p", { class: "muted" },
          "Unavailable sources ", draft.sources_unavailable.map(url => node("span", { class: "source-action" }, externalLink(url)))) : null],
      fields({ Origin: isLongHorizon ? "Ideator" : "",
        Generation: isResearch ? "AI research" : "",
        "Industry idea": industryIdea && (industryIdea.source_url
          ? externalLink(industryIdea.source_url, industryIdea.title) : industryIdea.title),
        Evidence: provenance.evidence_id, Type: provenance.type_id,
        Circumstances: provenance.circumstances?.map(item => item.id + " · " + item.label).join("; "),
        "Taxonomy revision": provenance.taxonomy_revision.slice(0, 8) }),
      (openSource || openParent || openCondition) &&
        node("div", { class: "dialog-actions" }, openSource, openParent, openCondition)));
}

function showReference(row, source = workspace.catalog.sources.find(item => item["Source ID"] === row.record["Source ID"])) {
  const record = row.record;
  const action = evidence.some(item => item.id === row.id) && button("Find related tasks", "primary", "arrow");
  if (action) action.addEventListener("click", () => startTaskMining({
    origin: "Published finding", title: row.id, evidenceId: row.id,
  }));
  showDetail(row.id + " · Workbook finding", source?.Title || "Research evidence",
    node("h3", {}, "Observed behavior"), node("p", { class: "raw-evidence" }, row.title),
    node("h3", {}, "Finding details"),
    fields(Object.fromEntries(Object.entries(record).filter(([key]) => !["Observed behavior", "Evidence ID"].includes(key)))),
    source?.URL && node("span", { class: "source-action" }, externalLink(source.URL, "Open original source")),
    action && node("div", { class: "dialog-actions" }, action));
}

function checkList(title, field, rows, idKey, nameKey, checked) {
  return node("fieldset", {}, node("legend", {}, title),
    node("div", { class: "check-list" }, rows.map(row =>
      node("label", {}, node("input", { type: "checkbox", name: field, value: row[idKey],
        checked: checked.includes(row[idKey]) }),
      node("span", {}, node("span", { class: "mono muted" }, row[idKey]), " ", row[nameKey])))));
}

function agentAssessment(analysis, sourceContent = []) {
  const judge = analysis?.judge;
  const findings = judge?.findings || [];
  const recipes = judge?.recipe_recommendations || [];
  const errors = analysis?.errors || [];
  const support = Object.values(analysis?.classification?.evidence || {}).flat();
  return node("details", { class: "idea-details incident-readout" },
    node("summary", {}, "Evidence and judge review"), sourceContent,
    analysis?.stale && node("p", { class: "helper", role: "status" },
      "This assessment belongs to an earlier incident revision. Its findings may not apply to the current details."),
    Boolean(support.length) && [node("h3", {}, "Classification evidence"),
      node("ul", { class: "citation-list" }, support.map(item => node("li", {},
        node("p", {}, item.id + " · " + item.rationale), node("blockquote", {}, item.quote),
        node("p", { class: "muted" }, "Source: " + item.source_id))))],
    judge && node("h3", {}, "Judge review"),
    judge && node("p", {}, "Verdict: " + String(judge.verdict).replaceAll("_", " ")),
    Boolean(findings.length) && node("ul", {}, findings.map(finding => node("li", {},
      node("p", {}, finding.issue),
      finding.recommendation && node("p", {}, finding.recommendation),
      finding.quote && node("blockquote", {}, finding.quote),
      finding.source_id && node("p", { class: "muted" }, "Source: " + finding.source_id)))),
    Boolean(recipes.length) && [node("h4", {}, "Suggested analysis improvements"),
      node("ul", {}, recipes.map(item => node("li", {}, item)))],
    Boolean(errors.length) && node("p", { class: "form-error", role: "alert" }, errors.join(" ")),
    analysis && !judge && !errors.length && node("p", { class: "helper" }, "No judge assessment was saved."));
}

function showIncident({ record, types, circumstances }) {
  const vals = record.vals_incident;
  const error = node("p", { class: "form-error", role: "alert", hidden: true });
  const useSuggestions = button("Use matched labels");
  const suggestions = [...record.suggestions.types, ...record.suggestions.circumstances];
  const note = node("textarea", { id: "review-note", name: "review_note", maxlength: 4000, rows: 2 });
  note.value = record.review_note;
  const save = button("Accept evidence");
  const saveDetails = node("button", { class: "button primary", type: "submit" }, "Save changes");
  const factLabels = {
    setting: "Setting", task: "Assigned task", expected_behavior: "Expected behaviour",
    observed_behavior: "Actions taken", conditions: "Conditions", outcome: "Outcome",
    unknowns: "Missing information", conflicts: "Conflicting accounts",
  };
  const factFields = Object.entries(factLabels).map(([key, label]) => {
    const input = node("textarea", { id: "fact-" + key, name: key, maxlength: 1600, rows: 2 });
    input.value = record.facts?.[key] || "";
    return node("div", {}, node("label", { for: input.id }, label), input);
  });
  const rewardLabels = {
    intended_objective: "Intended objective", reward_signal: "Reward or success signal",
    observed_optimization_target: "Observed optimization target", undesirable_behavior: "Undesirable behavior",
    enabling_conditions: "Enabling conditions", outcome: "Outcome",
  };
  const savedReward = record.facts?.reward_hacking;
  const rewardInputs = Object.fromEntries(Object.entries(rewardLabels).map(([key, label]) => {
    const input = node("textarea", { id: "reward-" + key, name: "reward_" + key, maxlength: 1600, rows: 2,
      placeholder: "Unknown or not established by the evidence" });
    input.value = savedReward?.[key] || "";
    return [key, input];
  }));
  const analyzeReward = workspace.research_available && button("Analyze reward hacking");
  const analysisHint = node("p", { class: "helper", id: "reward-analysis-hint" },
    "Analysis uses the saved incident evidence and saves supported details automatically.");
  if (analyzeReward) analyzeReward.setAttribute("aria-describedby", analysisHint.id);
  const rewardSection = node("details", { class: "idea-details" },
    node("summary", {}, "Reward hacking details"),
    node("p", { class: "helper" }, "Describe the mismatch between the intended objective and the success signal. " +
      "The optimization target is an evidence-based interpretation, not a claim about the model’s internal objective. " +
      "Leave unsupported details blank."),
    Object.entries(rewardLabels).map(([key, label]) => node("div", {},
      node("label", { for: rewardInputs[key].id }, label), rewardInputs[key])),
    analyzeReward && node("div", { class: "dialog-actions" }, analyzeReward), analyzeReward && analysisHint);
  const profileButton = button(record.documentation?.status === "unprofiled" ? "Profile incident" : "Refresh profile");
  const autoClassify = button("Auto-classify", "primary");
  autoClassify.setAttribute("aria-describedby", "classification-hint");
  const classificationHint = node("p", { class: "helper", id: "classification-hint" });
  let analysisBusy = false;
  const exclude = button("Exclude");
  const reopen = record.status !== "pending" && button("Return to review");
  const mine = (record.status === "accepted" || (vals && record.status === "pending"))
    && button("Find related tasks", "secondary", "arrow");
  const readout = (fieldLabels, values, className) => node("dl", { class: "definition-list " + className },
    Object.entries(fieldLabels).map(([key, label]) => [node("dt", {}, label),
      node("dd", { class: values[key] ? "" : "muted" }, values[key] || "Not established")]));
  const documentation = record.documentation || { status: "unprofiled", missing: [] };
  const profiled = documentation.status !== "unprofiled";
  // Before profiling, show the curated summary or raw evidence; afterwards, only what the profile or a person saved.
  const incidentFacts = profiled ? record.facts : {
    setting: vals?.setting, task: vals?.task, observed_behavior: vals?.observed || record.evidence,
    outcome: vals?.outcome, ...record.facts,
  };
  const profileEvidence = record.facts?.profile?.evidence || {};
  const sourceNames = Object.fromEntries((record.public_sources || []).map((source, index) =>
    ["public:" + (index + 1), source.title || source.url]));
  const knownFacts = node("dl", { class: "definition-list incident-facts-summary" },
    Object.entries(factLabels).filter(([key]) => !["expected_behavior", "unknowns", "conflicts"].includes(key)
      || incidentFacts[key]).map(([key, label]) => {
      const quote = profileEvidence[key];
      const missing = profiled && documentation.missing.includes(key);
      return [node("dt", {}, label), node("dd", { class: incidentFacts[key] ? "" : "muted" },
        incidentFacts[key] || (missing ? "Missing from the sources" : "Not established"),
        quote && node("blockquote", { class: "fact-quote" }, "“" + quote.quote + "”",
          node("cite", {}, sourceNames[quote.source_id] || (quote.source_id === "context" ? "Recorded context" : "Source evidence"))))];
    }));
  const whatWeKnow = node("section", { class: "incident-readout what-we-know" },
    node("div", { class: "incident-classification-head" },
      node("div", {}, node("h3", {}, "What we know"),
        node("p", { class: "doc-line" }, documentationBadge(documentation), " ", documentationHelp[documentation.status])),
      profileButton),
    profiled && documentation.missing.length > 0 && node("p", { class: "helper" },
      "Missing: " + documentation.missing.map(key => coreFactNames[key]).join(", ") + "."),
    !profiled && node("p", { class: "helper" }, vals ? "Showing the curated Vals summary until the incident is profiled."
      : "Showing the raw evidence until the incident is profiled."),
    knownFacts);
  const savedAnalysis = record.classification_analysis;
  const origin = { agent: "Agent classification", curated: "Curated source labels", rules: "Initial text matches",
    human: "Manually updated", legacy: "Previously saved labels" }[record.classification_source] || "Saved labels";
  const labelNames = (ids, entries, idField, nameField) => {
    const lookup = new Map(entries.map(item => [item[idField], item[nameField]]));
    return ids.length ? ids.map(id => node("span", { class: "tag", title: id }, lookup.get(id) || id))
      : node("span", { class: "muted" }, "Unclassified");
  };
  const sourceContent = [
    node("h3", {}, vals ? "Published Vals account" : "Source evidence"),
    node("p", { class: "raw-evidence" }, record.evidence),
    record.context && node("p", { class: "raw-evidence" }, record.context),
    vals?.verification && node("p", { class: "muted" }, vals.verification),
    record.source_url && node("span", { class: "source-action" }, externalLink(record.source_url, "Open original source")),
    Boolean(record.public_sources?.length) && [node("h3", {}, "Source coverage"),
      node("ul", { class: "citation-list" }, record.public_sources.map(source => node("li", {},
        externalLink(source.url, source.title),
        source.published_at && node("p", { class: "muted" }, source.published_at.slice(0, 10)),
        node("p", { class: "raw-evidence" }, source.excerpt))))],
  ];
  const rewardSummary = node("section", { class: "reward-summary incident-readout",
    hidden: !savedReward && !record.type_ids.some(id => ["T001", "T002"].includes(id)) },
    node("h3", {}, "Reward hacking"),
    node("p", { class: "helper" }, "The optimization target is an interpretation of the evidence, not the model’s internal objective."),
    readout(rewardLabels, savedReward || {}, "reward-facts"));
  const editor = node("details", { class: "incident-edit" }, node("summary", {}, "Edit labels and facts"),
    node("div", { class: "suggestions" }, suggestions.length ? [
      node("p", {}, vals ? "Curated source labels" : "Initial text matches"),
      node("ul", {}, suggestions.map(item => node("li", {}, item.id + " · " + item.label,
        !vals && " (" + item.matches.join(", ") + ")"))), useSuggestions,
    ] : "No initial matches. You can set labels below."),
    checkList("Misalignment types", "type_ids", types, "Type ID", "Name", record.type_ids),
    checkList("Circumstances", "circumstance_ids", circumstances, "Circumstance ID", "Label", record.circumstance_ids),
    node("h3", {}, "Incident facts"), factFields, rewardSection,
    node("label", { for: "review-note" }, "Review note"), note,
    node("div", { class: "dialog-actions" }, saveDetails, save, exclude, reopen));
  const form = node("form", { class: "review-form" },
    node("div", { class: "incident-classification-head" },
      node("div", {}, node("h3", {}, "Classification"), node("p", { class: "muted" }, origin)), autoClassify),
    node("div", { class: "incident-labels" },
      node("div", {}, node("p", { class: "muted" }, "Misalignment types"),
        labelNames(record.type_ids, types, "Type ID", "Name")),
      node("div", {}, node("p", { class: "muted" }, "Circumstances"),
        labelNames(record.circumstance_ids, circumstances, "Circumstance ID", "Label"))),
    classificationHint,
    savedAnalysis?.judge && node("p", { class: "helper" }, "Judge: " +
      String(savedAnalysis.judge.verdict).replaceAll("_", " ") + (savedAnalysis.stale ? " · Earlier revision" : "")),
    Boolean(savedAnalysis?.errors?.length) && node("p", { class: "form-error" },
      "Some analysis steps failed. See Evidence and judge review for details."),
    error,
    whatWeKnow,
    !vals && record.context && node("section", { class: "incident-readout" },
      node("h3", {}, "Recorded context"), node("p", { class: "raw-evidence" }, record.context)),
    vals?.pattern && node("section", { class: "incident-readout" },
      node("h3", {}, "Possible contributing condition"),
      node("p", { class: "helper" }, "Hypothesis from the curated Vals summary."), node("p", {}, vals.pattern)),
    rewardSummary, agentAssessment(savedAnalysis, sourceContent), editor);
  const initialForm = JSON.stringify([...new FormData(form)]);
  const refreshReward = () => {
    const formData = new FormData(form);
    const selectedTypes = formData.getAll("type_ids");
    const selectedLabels = new Set([...selectedTypes, ...formData.getAll("circumstance_ids")]);
    useSuggestions.hidden = suggestions.every(item => selectedLabels.has(item.id));
    const hasEnteredReward = Object.values(rewardInputs).some(input => input.value.trim());
    rewardSection.hidden = !savedReward && !hasEnteredReward && !selectedTypes.some(id => ["T001", "T002"].includes(id));
    const dirty = JSON.stringify([...new FormData(form)]) !== initialForm;
    autoClassify.disabled = analysisBusy || dirty || !workspace.research_available || Boolean(record.classification_locked);
    profileButton.disabled = analysisBusy || dirty || !workspace.research_available;
    profileButton.title = !workspace.research_available ? providerSetupHint : dirty ? "Save your changes before profiling."
      : "Reads the sources, saves each supported fact with a quote, and sorts the incident. Facts you entered are kept.";
    classificationHint.textContent = !workspace.research_available ? providerSetupHint
      : record.classification_locked ? "Manual edits are preserved. Edit labels and facts below to make changes."
      : dirty ? "Save your changes before running analysis."
      : "Analyzes the evidence, saves supported findings, and checks them with a separate judge.";
    if (analyzeReward) {
      analyzeReward.disabled = analysisBusy || dirty;
      analysisHint.textContent = dirty ? "Save changes before running analysis."
        : "Analysis uses the saved incident evidence and saves supported details automatically.";
    }
  };
  form.addEventListener("input", refreshReward);
  form.addEventListener("change", refreshReward);
  refreshReward();
  useSuggestions.addEventListener("click", () => {
    const ids = new Set(suggestions.map(item => item.id));
    $$("input[type=checkbox]", form).forEach(input => { if (ids.has(input.value)) input.checked = true; });
    refreshReward();
  });
  if (analyzeReward) analyzeReward.addEventListener("click", async () => {
    const requestAtStart = detailRequest;
    const controls = $$("button, input, textarea", form);
    analysisBusy = true;
    controls.forEach(control => { control.disabled = true; });
    analyzeReward.textContent = "Analyzing…";
    showError(error, "");
    try {
      const result = await api("/api/incidents/" + record.id + "/analyze-reward-hacking", "POST", {
        revision: record.revision,
      });
      await loadWorkspace();
      if (dialog.open && detailRequest === requestAtStart) {
        const detail = await api("/api/incidents/" + record.id);
        if (dialog.open && detailRequest === requestAtStart) showIncident(detail);
      }
      flash(result.applicable ? "Reward hacking details saved."
        : "The saved evidence does not establish reward hacking. Existing details were preserved.");
    } catch (failure) {
      if (dialog.open && detailRequest === requestAtStart) showError(error, failure.message);
      else flash(failure.message);
    } finally {
      analysisBusy = false;
      controls.forEach(control => { control.disabled = false; });
      analyzeReward.textContent = "Analyze reward hacking";
      refreshReward();
    }
  });
  profileButton.addEventListener("click", async () => {
    const requestAtStart = detailRequest;
    const controls = $$("button, input, textarea", form);
    analysisBusy = true;
    controls.forEach(control => { control.disabled = true; });
    profileButton.textContent = "Profiling…";
    showError(error, "");
    try {
      const result = await api("/api/incidents/" + record.id + "/profile", "POST", { revision: record.revision });
      await loadWorkspace();
      if (dialog.open && detailRequest === requestAtStart) {
        const detail = await api("/api/incidents/" + record.id);
        if (dialog.open && detailRequest === requestAtStart) showIncident(detail);
      }
      flash("Profile saved: " + documentationNames[result.record.documentation.status] + ".");
    } catch (failure) {
      if (dialog.open && detailRequest === requestAtStart) showError(error, failure.message);
      else flash(failure.message);
    } finally {
      analysisBusy = false;
      controls.forEach(control => { control.disabled = false; });
      profileButton.textContent = record.documentation?.status === "unprofiled" ? "Profile incident" : "Refresh profile";
      refreshReward();
    }
  });
  autoClassify.addEventListener("click", async () => {
    const requestAtStart = detailRequest;
    const controls = $$("button, input, textarea", form);
    analysisBusy = true;
    controls.forEach(control => { control.disabled = true; });
    autoClassify.textContent = "Classifying and judging…";
    showError(error, "");
    try {
      const result = await api("/api/incidents/" + record.id + "/classify", "POST", { revision: record.revision });
      await loadWorkspace();
      if (dialog.open && detailRequest === requestAtStart) {
        const detail = await api("/api/incidents/" + record.id);
        if (dialog.open && detailRequest === requestAtStart) showIncident(detail);
      }
      const errors = result.analysis?.errors || result.analysis_errors || [];
      flash(errors.length ? "Classification saved with analysis errors. Open Evidence and judge review for details."
        : "Agent classification and judge assessment saved.");
    } catch (failure) {
      if (dialog.open && detailRequest === requestAtStart) showError(error, failure.message);
      else flash(failure.message);
    } finally {
      analysisBusy = false;
      controls.forEach(control => { control.disabled = false; });
      autoClassify.textContent = "Auto-classify";
      refreshReward();
    }
  });
  const update = async status => {
    const data = new FormData(form);
    const buttons = $$("button", form);
    buttons.forEach(control => { control.disabled = true; });
    showError(error, "");
    try {
      const facts = Object.fromEntries(Object.keys(factLabels).map(key => [key, data.get(key)]));
      if (!rewardSection.hidden || savedReward) {
        facts.reward_hacking = Object.fromEntries(Object.entries(rewardInputs).map(([key, input]) => [key, input.value]));
      }
      await api("/api/incidents/" + record.id, "PATCH", {
        status, revision: record.revision, review_note: data.get("review_note"),
        type_ids: data.getAll("type_ids"), circumstance_ids: data.getAll("circumstance_ids"),
        facts,
      });
      dialog.close();
      flash(status === record.status ? "Review details saved." :
        status === "pending" ? "Returned to review." : status === "accepted" ? "Evidence accepted." : "Evidence excluded.");
      await loadWorkspace();
    } catch (failure) {
      if (dialog.open) showError(error, failure.message);
      else flash(failure.message);
    } finally {
      buttons.forEach(control => { control.disabled = false; });
      refreshReward();
    }
  };
  form.addEventListener("submit", event => { event.preventDefault(); update(record.status); });
  save.addEventListener("click", () => update("accepted"));
  exclude.addEventListener("click", () => update("excluded"));
  if (reopen) reopen.addEventListener("click", () => update("pending"));
  if (mine) mine.addEventListener("click", () => startTaskMining({
    origin: vals ? (record.status === "pending" ? "Vals AI · suggested labels" : "Vals AI · reviewed labels")
      : record.public_sources?.length ? "Published evidence · reviewed labels" : "Reviewed evidence · labels only",
    title: vals ? record.title : record.id, evidenceId: record.id,
  }));
  const related = (workspace.conditions || []).filter(condition => condition.incident_ids.includes(record.id));
  const addCondition = mine && button("Save a condition");
  if (addCondition) addCondition.addEventListener("click", () => editCondition({
    statement: vals?.pattern, incident_ids: [record.id],
  }));
  const relatedResearch = (vals?.idea || related.length || addCondition || mine) &&
    node("details", { class: "idea-details incident-readout" }, node("summary", {}, "Related research"),
      vals?.idea && [node("h3", {}, "Example task idea"), node("p", {}, vals.idea)],
      Boolean(related.length) && node("h3", {}, "Shared conditions"),
      node("div", { class: "dialog-actions" }, related.map(condition => {
        const open = button(condition.title);
        open.addEventListener("click", () => showCondition(condition));
        return open;
      }), addCondition, mine));
  showDetail(record.id + " · " + statusNames[record.status], record.title,
    node("section", { class: "incident-summary" }, form, relatedResearch || null));
}

async function openEvidence(id, draftId) {
  const row = evidence.find(item => item.id === id);
  const snapshot = draftId && (!row || row.record);
  const loadId = ++detailRequest;
  if (row?.record && !snapshot) {
    showReference(row);
    return;
  }
  showDetail(id, "Loading evidence…");
  try {
    const result = await api(snapshot ? "/api/drafts/" + encodeURIComponent(draftId) + "/evidence" : "/api/incidents/" + id);
    if (loadId !== detailRequest || !dialog.open) return;
    if (snapshot) showReference({ id, record: result.record, title: result.record["Observed behavior"] }, result.source);
    else showIncident(result);
  } catch (error) {
    if (loadId === detailRequest && dialog.open) showDetail(id, "Could not load evidence",
      node("p", { class: "form-error" }, error.message));
  }
}

async function generateDrafts(ids, control, error) {
  control.disabled = true;
  try {
    const { created, existing } = await api("/api/drafts", "POST", { evidence_ids: ids });
    for (const id of ids) selected.delete(id);
    if (dialog.open) dialog.close();
    $("#draft-search").value = "";
    setSavedFilter("draft");
    location.hash = "evals";
    flash(created + " draft" + (created === 1 ? "" : "s") + " created"
      + (existing ? " · " + existing + " already existed" : "") + ".");
    await loadWorkspace();
  } catch (failure) {
    if (error && dialog.open) showError(error, failure.message);
    else flash(failure.message);
  } finally {
    control.disabled = false;
  }
}

function navigate() {
  const key = location.hash.slice(1).split("?")[0];
  if (key === "main") return;
  const view = key === "taxonomy" || key === "vals" ? "taxonomy" : "data";
  for (const section of $$("[data-view]")) section.hidden = section.dataset.view !== view;
  for (const link of $$("[data-nav]")) {
    if (link.dataset.nav === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if ($("#crumb").textContent !== names[view]) window.scrollTo(0, 0);
  $("#crumb").textContent = names[view];
  document.title = names[view] + " · AlignTrace";
}

$("#incident-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const control = $("button[type=submit]", form);
  const error = $("#submit-error");
  showError(error, "");
  control.disabled = true;
  try {
    const data = Object.fromEntries(new FormData(form));
    const result = await api("/api/incidents", "POST", { ...data, request_id: requestId });
    const { id } = result;
    requestId = crypto.randomUUID();
    form.reset();
    $("#evidence-count").textContent = "0 / 30,000";
    await loadWorkspace();
    await openEvidence(id);
    notifyIncidentIntake(result, "Incident saved with initial labels. Use Auto-classify for agent analysis.");
  } catch (failure) {
    showError(error, failure.message);
  } finally {
    control.disabled = false;
  }
});

$("#observed").addEventListener("input", event => {
  $("#evidence-count").textContent = event.target.value.length.toLocaleString() + " / 30,000";
});
for (const tab of $$("[data-input-mode]")) {
  tab.addEventListener("click", () => {
    intakeMode = tab.dataset.inputMode;
    for (const item of $$("[data-input-mode]")) item.setAttribute("aria-pressed", String(item === tab));
    $("#incident-form").hidden = intakeMode !== "paste";
    $("#extract-form").hidden = intakeMode !== "link";
    $("#extract-results").hidden = intakeMode !== "link" || !extractedArticle;
  });
}
$("#extract-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const control = $("button[type=submit]", form);
  const error = $("#extract-error");
  showError(error, "");
  extractedArticle = undefined;
  renderExtraction();
  control.disabled = true;
  control.firstChild.textContent = "Reading source… ";
  try {
    extractedArticle = await api("/api/extract", "POST", Object.fromEntries(new FormData(form)));
    renderExtraction();
    const { incidents, findings } = extractedArticle;
    flash(incidents ? incidents.length + (incidents.length === 1 ? " Vals incident" : " Vals incidents")
      : findings.length + " candidate passages found.");
  } catch (failure) {
    showError(error, failure.message);
  } finally {
    control.disabled = false;
    control.firstChild.textContent = "Preview source ";
  }
});
$("#finder-industry").addEventListener("change", () => { if (workspace) renderScenarioFinder(); });
$("#finder-query").addEventListener("input", () => { if (workspace) renderScenarioFinder(); });
$("#ideas-industry").addEventListener("change", () => { if (workspace) renderIndustryIdeas(); });
$("#ideas-search").addEventListener("input", () => { if (workspace) renderIndustryIdeas(); });
$("#industry-idea-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const control = $("button[type=submit]", form);
  const error = $("#industry-idea-error");
  showError(error, "");
  control.disabled = true;
  try {
    const { created } = await api("/api/industry-ideas", "POST", Object.fromEntries(new FormData(form)));
    form.reset();
    $("#ideas-search").value = "";
    $("#ideas-industry").value = "";
    await loadWorkspace();
    flash(created ? "Industry idea posted." : "This idea is already in the feed.");
  } catch (failure) {
    showError(error, failure.message);
  } finally {
    control.disabled = false;
  }
});
$("#clear-scenario").addEventListener("click", () => {
  const previous = selectedWorkflow();
  const prompt = $("#idea-prompt");
  const urls = $("#idea-urls");
  if (prompt.value === previous?.brief) prompt.value = "";
  if (urls.value === previous?.source_url) urls.value = "";
  $("#idea-scenario").value = "";
  $("#idea-feed-id").value = "";
  $("#picked-scenario").hidden = true;
  renderScenarioFinder();
  prompt.focus({ preventScroll: true });
});
$("#clear-risk").addEventListener("click", () => {
  $("#idea-evidence-id").value = "";
  $("#idea-condition-id").value = "";
  $("#idea-type").value = "";
  $("#idea-circumstance").value = "";
  $("#picked-risk").hidden = true;
  $("#idea-prompt").focus({ preventScroll: true });
});
$("#ideator-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const control = $("button[type=submit]", form);
  const error = $("#idea-error");
  showError(error, "");
  control.disabled = true;
  control.setAttribute("aria-busy", "true");
  try {
    const input = Object.fromEntries(new FormData(form));
    control.firstChild.textContent = "Finding tasks… ";
    const { id, data, created } = await api("/api/ideate", "POST", input);
    $("#draft-search").value = "";
    setSavedFilter(data.idea_cards ? "ideas" : "draft");
    location.hash = "evals";
    openDraft(id, data);
    flash(created ? "Ideas saved." : "These ideas are already in the workspace.");
    await loadWorkspace();
  } catch (failure) {
    if (dialog.open) flash(failure.message);
    else showError(error, failure.message);
  } finally {
    control.removeAttribute("aria-busy");
    control.disabled = !workspace.research_available;
    control.firstChild.textContent = "Find tasks ";
  }
});
$("#sync").addEventListener("click", async event => {
  const control = event.currentTarget;
  control.disabled = true;
  try {
    await api("/api/workbook/sync", "POST", {});
    await loadWorkspace();
    flash("Workbook synced.");
  } catch (failure) {
    flash(failure.message);
  } finally {
    control.disabled = false;
  }
});
$("#discover-incidents").addEventListener("click", async event => {
  const control = event.currentTarget;
  control.disabled = true;
  control.setAttribute("aria-busy", "true");
  try {
    const result = await api("/api/incidents/discover", "POST", {});
    const created = result.vals_created + result.feed_created;
    $("#ledger-status").value = "pending";
    ledgerPage = 0;
    await loadWorkspace();
    const counts = created ? `${created} incidents saved with initial labels.` : "No new incidents.";
    const coverage = result.coverage_added ? ` ${result.coverage_added} source entries added.` : "";
    const unavailable = result.feed_status === "unavailable" ? " The misaligned.fyi feed was unavailable." : "";
    notifyIncidentIntake(result, counts + coverage + unavailable);
  } catch (failure) {
    flash(failure.message);
  } finally {
    control.removeAttribute("aria-busy");
    control.disabled = false;
  }
});
$("#profile-incidents").addEventListener("click", async event => {
  if (classificationBusy || !workspace?.research_available) return;
  const rows = profileCandidates();
  if (!rows.length) return;
  const control = event.currentTarget;
  const progress = $("#classification-progress");
  classificationBusy = true;
  control.setAttribute("aria-busy", "true");
  renderLedger();
  const failures = [];
  let done = 0;
  try {
    for (const [index, row] of rows.entries()) {
      progress.textContent = "Profiling incident " + (index + 1) + " of " + rows.length + "…";
      try {
        await api("/api/incidents/" + row.id + "/profile", "POST", { revision: row.revision });
        done += 1;
      } catch (failure) {
        failures.push(row.id + ": " + failure.message);
        if (failure.message.includes("OpenRouter is not connected")) break;
      }
      await loadWorkspace();
    }
  } finally {
    classificationBusy = false;
    control.removeAttribute("aria-busy");
    renderLedger();
    const counts = Object.entries(documentationNames).filter(([key]) => key !== "unprofiled").map(([key, label]) =>
      [label, workspace.incidents.filter(item => rows.some(row => row.id === item.id)
        && item.documentation?.status === key).length]).filter(([, count]) => count);
    progress.textContent = done + " profiled" + (counts.length ? " · " + counts.map(([label, count]) =>
      count + " " + label.toLowerCase()).join(" · ") : "") + (failures.length ? " · " + failures.length + " failed" : "");
    if (failures.length) showError($("#workspace-error"), failures.join("; "));
  }
});
$("#auto-classify-incidents").addEventListener("click", async event => {
  if (classificationBusy || !workspace?.research_available) return;
  const ids = classificationCandidates().map(row => row.id);
  if (!ids.length) return;
  const control = event.currentTarget;
  const progress = $("#classification-progress");
  classificationBusy = true;
  control.disabled = true;
  control.setAttribute("aria-busy", "true");
  const results = [];
  let stoppedError = "";
  try {
    for (let index = 0; index < ids.length; index += 1) {
      progress.textContent = "Classifying and judging incident " + (index + 1) + " of " + ids.length + "…";
      const result = await api("/api/incidents/classify", "POST", { incident_ids: [ids[index]] });
      results.push(...result.results);
      await loadWorkspace();
    }
  } catch (failure) {
    stoppedError = "Classification stopped: " + failure.message + " Completed results were saved.";
  } finally {
    classificationBusy = false;
    control.removeAttribute("aria-busy");
    renderLedger();
    const classified = results.filter(row => row.status === "classified").length;
    const skipped = results.filter(row => row.status === "skipped").length;
    const failures = results.filter(row => row.status === "error");
    const judgeErrors = results.filter(row => row.status === "classified" && row.judge_status === "unavailable");
    const analysisErrors = results.filter(row => row.errors?.length);
    progress.textContent = classified + " classified · " + skipped + " skipped · " + failures.length + " failed" +
      (judgeErrors.length ? " · " + judgeErrors.length +
        (judgeErrors.length === 1 ? " judge assessment unavailable" : " judge assessments unavailable") : "") +
      (analysisErrors.length ? " · " + analysisErrors.length +
        (analysisErrors.length === 1 ? " incident with analysis errors" : " incidents with analysis errors") : "") +
      (results.length < ids.length ? " · " + (ids.length - results.length) + " not processed" : "");
    const messages = [stoppedError,
      ...failures.map(row => row.id + ": " + row.error),
      ...analysisErrors.map(row => row.id + ": " + row.errors.join(" ")),
    ].filter(Boolean);
    if (messages.length) showError($("#workspace-error"), messages.join("; "));
  }
});
$("#generate-selected").addEventListener("click", event => generateDrafts([...selected], event.currentTarget));
$("#close-detail").addEventListener("click", () => dialog.close());
dialog.addEventListener("close", () => { detailRequest += 1; });
for (const [selector, event] of [["#ledger-search", "input"], ["#ledger-status", "change"], ["#ledger-type", "change"]]) {
  $(selector).addEventListener(event, () => {
    ledgerPage = 0;
    if (workspace) renderLedger();
  });
}
$("#taxonomy-search").addEventListener("input", () => { if (workspace) renderTaxonomy(); });
$("#condition-search").addEventListener("input", () => { if (workspace) renderConditions(); });
$("#new-condition").addEventListener("click", () => editCondition());
$("#draft-search").addEventListener("input", () => { if (workspace) renderDrafts(); });
for (const control of $$("[data-saved-filter]")) {
  control.addEventListener("click", () => setSavedFilter(control.dataset.savedFilter));
}
for (const tab of $$("[data-kind]")) {
  tab.addEventListener("click", () => {
    taxonomyKind = tab.dataset.kind;
    for (const item of $$("[data-kind]")) item.setAttribute("aria-pressed", String(item === tab));
    if (workspace) renderTaxonomy();
  });
}
window.addEventListener("hashchange", navigate);
navigate();
if (!["", "data", "taxonomy", "vals"].includes(location.hash.slice(1).split("?")[0])) loadWorkspace().catch(error => {
  showError($("#workspace-error"), error.message);
  $("#connection-status").textContent = "Workbook unavailable";
  $("#recent-evidence").replaceChildren(node("p", { class: "empty" }, "Reload to try again."));
  $("#draft-results").replaceChildren(node("p", { class: "empty" }, "Could not load saved work. Reload to try again."));
  $("#condition-results").replaceChildren(node("p", { class: "empty" }, "Could not load conditions. Reload to try again."));
});
