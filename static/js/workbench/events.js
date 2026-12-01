"use strict";
/* Legacy workbench: form and toolbar actions, their event wiring, and the initial workspace load. */

async function submitIncident(event) {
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
}

function updateEvidenceCount(event) {
  $("#evidence-count").textContent = event.target.value.length.toLocaleString() + " / 30,000";
}

function selectIntakeMode(tab) {
  intakeMode = tab.dataset.inputMode;
  for (const item of $$("[data-input-mode]")) item.setAttribute("aria-pressed", String(item === tab));
  $("#incident-form").hidden = intakeMode !== "paste";
  $("#extract-form").hidden = intakeMode !== "link";
  $("#extract-results").hidden = intakeMode !== "link" || !extractedArticle;
}

async function previewSource(event) {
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
}

async function postIndustryIdea(event) {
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
}

function clearPickedScenario() {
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
}

function clearPickedRisk() {
  $("#idea-evidence-id").value = "";
  $("#idea-condition-id").value = "";
  $("#idea-type").value = "";
  $("#idea-circumstance").value = "";
  $("#picked-risk").hidden = true;
  $("#idea-prompt").focus({ preventScroll: true });
}

async function mineTasks(event) {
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
}

async function syncWorkbook(event) {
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
}

async function discoverIncidents(event) {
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
}

async function profileIncidents(event) {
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
}

async function classifyIncidents(event) {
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
}

function refilterLedger() {
  ledgerPage = 0;
  if (workspace) renderLedger();
}

function selectTaxonomyKind(tab) {
  taxonomyKind = tab.dataset.kind;
  for (const item of $$("[data-kind]")) item.setAttribute("aria-pressed", String(item === tab));
  if (workspace) renderTaxonomy();
}

function showWorkspaceUnavailable(error) {
  showError($("#workspace-error"), error.message);
  $("#connection-status").textContent = "Workbook unavailable";
  $("#recent-evidence").replaceChildren(node("p", { class: "empty" }, "Reload to try again."));
  $("#draft-results").replaceChildren(node("p", { class: "empty" }, "Could not load saved work. Reload to try again."));
  $("#condition-results").replaceChildren(node("p", { class: "empty" }, "Could not load conditions. Reload to try again."));
}

$("#incident-form").addEventListener("submit", submitIncident);
$("#observed").addEventListener("input", updateEvidenceCount);
for (const tab of $$("[data-input-mode]")) tab.addEventListener("click", () => selectIntakeMode(tab));
$("#extract-form").addEventListener("submit", previewSource);
$("#finder-industry").addEventListener("change", () => { if (workspace) renderScenarioFinder(); });
$("#finder-query").addEventListener("input", () => { if (workspace) renderScenarioFinder(); });
$("#ideas-industry").addEventListener("change", () => { if (workspace) renderIndustryIdeas(); });
$("#ideas-search").addEventListener("input", () => { if (workspace) renderIndustryIdeas(); });
$("#industry-idea-form").addEventListener("submit", postIndustryIdea);
$("#clear-scenario").addEventListener("click", clearPickedScenario);
$("#clear-risk").addEventListener("click", clearPickedRisk);
$("#ideator-form").addEventListener("submit", mineTasks);
$("#sync").addEventListener("click", syncWorkbook);
$("#discover-incidents").addEventListener("click", discoverIncidents);
$("#profile-incidents").addEventListener("click", profileIncidents);
$("#auto-classify-incidents").addEventListener("click", classifyIncidents);
$("#generate-selected").addEventListener("click", event => generateDrafts([...selected], event.currentTarget));
$("#close-detail").addEventListener("click", () => dialog.close());
dialog.addEventListener("close", () => { detailRequest += 1; });
for (const [selector, event] of [["#ledger-search", "input"], ["#ledger-status", "change"], ["#ledger-type", "change"]]) {
  $(selector).addEventListener(event, refilterLedger);
}
$("#taxonomy-search").addEventListener("input", () => { if (workspace) renderTaxonomy(); });
$("#condition-search").addEventListener("input", () => { if (workspace) renderConditions(); });
$("#new-condition").addEventListener("click", () => editCondition());
$("#draft-search").addEventListener("input", () => { if (workspace) renderDrafts(); });
for (const control of $$("[data-saved-filter]")) {
  control.addEventListener("click", () => setSavedFilter(control.dataset.savedFilter));
}
for (const tab of $$("[data-kind]")) tab.addEventListener("click", () => selectTaxonomyKind(tab));
if (!["", "data", "taxonomy", "vals"].includes(parseHash()[0])) loadWorkspace().catch(showWorkspaceUnavailable);
