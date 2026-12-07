"use strict";
/* Task enhancement: turns one task idea into a starting kit for building it — the systems the agent would use, the
   people around it, open data to seed it, and the documents waiting for it on day one.
   The model suggests; code checks links, licences and coverage; a person confirms the suggestions.
   Relies on core.js and runs.js. */
(() => {
  const sections = [
    { key: "systems", title: "Systems the agent uses", noun: "system", label: item => item.name, render: systemItem,
      intro: "Software the agent works in, and how to fake it." },
    { key: "people", title: "People involved", noun: "person", plural: "people", label: item => item.role, render: personItem,
      intro: "Who the agent deals with." },
    { key: "data", title: "Open data and code", noun: "resource", label: item => item.name, render: dataItem,
      intro: "To fill the systems with. Licences checked by code." },
    { key: "artifacts", title: "Starting documents", noun: "document", label: item => item.title, render: artifactItem,
      intro: "What the agent finds on day one." },
  ];
  const stageNames = { exploratory: "Guess", sourced: "Backed by a source", expert_reviewed: "Reviewed by an expert", validated: "Validated" };
  const candidateStatusNames = { shortlisted: "Shortlisted", candidate: "Not yet reviewed" };
  const linkChecks = { ok: ["Link works", "good"], redirected: ["Link moved", "caution"], blocked: ["Couldn't check link", "neutral"], broken: ["Link broken", "bad"] };
  // An unclear licence means the terms need checking, so it shares that badge; the details name the licence.
  const licenceClasses = { allowed: ["OK to use", "good"], flagged: ["Check terms", "caution"], blocked: ["Can't use", "bad"], unknown: ["Check terms", "caution"] };
  const accessLevels = { open: "Open", registration: "Sign-up needed", credentialed: "Credentials needed" };
  const linkNotes = { redirected: "Moved", blocked: "Couldn't check it", broken: "Broken" };
  const dataOrigins = { yes: "Synthetic", no: "Real", unknown: "Not stated" };
  const simulations = { scripted: "A fixed script", llm: "The model, in character" };
  const dataKinds = { dataset: "Dataset", repo: "Code repository", standard: "Data standard", generator: "Tool that makes test data" };
  const artifactTypes = { record: "Record", document: "Document", message: "Message", log: "Log" };
  // Short, plain names for the checks. Checks saved earlier carry older titles, so the name comes from the key.
  const checkNames = { tools_covered: "Every tool has a system", actors_covered: "Everyone is described",
    write_permissions_mapped: "Every change is in a system", circumstance_planted: "Tricky situation is hidden",
    personas_neutral: "No one gives the behaviour away", data_licences: "All data can be used" };
  const sectionStateNames = { pending: "Waiting to start.", running: "Working on this section…" };

  let environments = [];
  let modelAvailable = false;
  let enhancementAvailable = true;
  let candidates = [];
  let stage = null;
  let enhancements = [];
  let shownId = "";
  let stopWatching = () => {};

  const encoded = id => encodeURIComponent(id);
  const isOpen = () => parseHash()[0] === "enhancement";
  const environmentId = () => $("#enhancement-environment").value;
  const candidateId = () => $("#enhancement-candidate").value;
  const chosenCandidate = () => candidates.find(candidate => candidate.id === candidateId());
  const shownEnhancement = () => enhancements.find(enhancement => enhancement.id === shownId);
  const enhancementIsActive = enhancement => Boolean(enhancement) && ["queued", "running"].includes(enhancement.status);
  const asList = value => Array.isArray(value) ? value.filter(Boolean) : value ? [value] : [];
  const listText = value => asList(value).join(", ");
  const dateOnly = value => { const date = new Date(value); return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(undefined, { dateStyle: "medium" }); };
  const badge = (table, key) => table[key] && pill(...table[key]);
  // The server nests GitHub's answers under verification.github; the first contract had them flat. Accept both.
  const githubOf = verification => verification.github || verification;

  /* ---- Data ---- */

  async function fetchEnvironments() {
    const result = await api("/api/environments");
    environments = result.environments;
    modelAvailable = result.model_available;
  }

  async function fetchCandidates(id) {
    if (!id) return [];
    const result = await api("/api/task-candidates?environment_id=" + encoded(id));
    return result.candidates.filter(candidate => candidate.status !== "rejected");
  }

  // A link straight to a task idea names no environment, so look the task idea up among all of them.
  async function environmentOf(id) {
    const result = await api("/api/task-candidates");
    return result.candidates.find(candidate => candidate.id === id)?.environment_id || "";
  }

  async function fetchStage(id) {
    return (await api(`/api/task-candidates/${encoded(id)}/claims`)).stage;
  }

  // Resolves to null while the server has no enhancement endpoints yet.
  async function fetchEnhancements(id) {
    const result = await apiIfAvailable(`/api/task-candidates/${encoded(id)}/enhancements`);
    return result && result.enhancements;
  }

  /* Polls an enhancement until it finishes. Returns a function that stops polling. */
  function watchEnhancement(id, onUpdate) {
    let stopped = false;
    let timer;
    const tick = async () => {
      try {
        const enhancement = await api("/api/enhancements/" + encoded(id));
        if (stopped) return;
        onUpdate(enhancement);
        if (enhancementIsActive(enhancement)) timer = setTimeout(tick, 2500);
      } catch {
        if (!stopped) timer = setTimeout(tick, 6000);
      }
    };
    timer = setTimeout(tick, 1500);
    return () => { stopped = true; clearTimeout(timer); };
  }

  /* ---- Choosing an environment and a task idea ---- */

  async function open() {
    stopWatching();
    showError($("#enhancement-error"), "");
    try {
      await fetchEnvironments();
      const params = parseHash()[1];
      const requestedCandidate = params.get("candidate") || candidateId();
      const requestedEnvironment = params.get("environment")
        || (params.get("candidate") ? await environmentOf(requestedCandidate) : environmentId());
      renderEnvironmentOptions(requestedEnvironment);
      await chooseEnvironment(requestedCandidate);
    } catch (error) {
      showError($("#enhancement-error"), "Could not load task ideas. " + error.message);
    }
  }

  async function chooseEnvironment(requestedCandidate = "") {
    const id = environmentId();
    candidates = [];
    renderCandidateOptions();
    const loaded = await fetchCandidates(id);
    if (id !== environmentId()) return;
    candidates = loaded;
    renderCandidateOptions(requestedCandidate);
    await chooseCandidate();
  }

  async function chooseCandidate() {
    stopWatching();
    const id = candidateId();
    stage = null; enhancements = []; shownId = ""; enhancementAvailable = true;
    renderTaskSummary();
    renderEnhanceControl();
    renderResult();
    if (!id) return;
    fetchStage(id).then(loaded => { if (id === candidateId()) { stage = loaded; renderTaskSummary(); } }).catch(() => {});
    try {
      const loaded = await fetchEnhancements(id);
      if (id !== candidateId()) return;
      enhancementAvailable = loaded !== null;
      enhancements = loaded || [];
      shownId = enhancements[0]?.id || "";
    } catch (error) {
      if (id === candidateId()) showError($("#enhancement-error"), "Could not load enhancements. " + error.message);
    }
    renderEnhanceControl();
    renderResult();
    watchActive();
  }

  function rememberChoice() {
    const query = candidateId() ? "candidate=" + encoded(candidateId()) : environmentId() ? "environment=" + encoded(environmentId()) : "";
    history.replaceState(null, "", "#enhancement" + (query ? "?" + query : ""));
  }

  /* ---- Starting, retrying and following an enhancement ---- */

  function watchActive() {
    stopWatching();
    const active = enhancements.find(enhancementIsActive);
    if (active) stopWatching = watchEnhancement(active.id, replaceEnhancement);
  }

  function replaceEnhancement(updated) {
    const known = enhancements.some(item => item.id === updated.id);
    enhancements = known ? enhancements.map(item => item.id === updated.id ? updated : item) : [updated, ...enhancements];
    if (!known) shownId = updated.id;
    renderEnhanceControl();
    renderResult();
  }

  async function startEnhancement() {
    showError($("#enhancement-error"), "");
    $("#enhancement-start").disabled = true;
    let started;
    try {
      started = await api(`/api/task-candidates/${encoded(candidateId())}/enhancements`, "POST", {});
    } catch (error) {
      if (error.status === 503) modelAvailable = false;
      if (error.status === 404) enhancementAvailable = false;
      if (error.status === 409) await chooseCandidate();
      showError($("#enhancement-error"), error.message);
      renderEnhanceControl();
      return;
    }
    replaceEnhancement(started);
    watchActive();
  }

  async function retryEnhancement(enhancement) {
    replaceEnhancement(await api(`/api/enhancements/${encoded(enhancement.id)}/retry`, "POST", {}));
    watchActive();
  }

  async function setConfirmed(enhancement, item, confirmed) {
    const result = await api(`/api/enhancements/${encoded(enhancement.id)}/items/${encoded(item.id)}`, "PATCH", { confirmed });
    if (result && result.id === enhancement.id && result.sections) replaceEnhancement(result);
    else replaceEnhancement({ ...enhancement, confirmed: { ...enhancement.confirmed, [item.id]: confirmed } });
  }

  /* ---- Rendering: the picker ---- */

  function renderEnvironmentOptions(selected) {
    $("#enhancement-environment").replaceChildren(
      node("option", { value: "" }, environments.length ? "Choose an environment" : "Create an environment first"),
      ...environments.map(environment => node("option", { value: environment.id }, environment.name)));
    if (environments.some(environment => environment.id === selected)) $("#enhancement-environment").value = selected;
  }

  function candidateGroup(status) {
    const members = candidates.filter(candidate => candidate.status === status);
    return members.length > 0 && node("optgroup", { label: candidateStatusNames[status] },
      members.map(candidate => node("option", { value: candidate.id }, candidate.fields.title)));
  }

  function renderCandidateOptions(selected = "") {
    const prompt = !environmentId() ? "Choose an environment first" : candidates.length ? "Choose a task idea" : "No task ideas yet";
    setContent($("#enhancement-candidate"), node("option", { value: "" }, prompt), candidateGroup("shortlisted"), candidateGroup("candidate"));
    $("#enhancement-candidate").disabled = !candidates.length;
    if (candidates.some(candidate => candidate.id === selected)) $("#enhancement-candidate").value = selected;
  }

  function stageBadge() {
    if (!stage) return null;
    return node("span", { class: "stage-badge stage-" + stage.stage, title: stage.reasons?.join(" ") || null }, stageNames[stage.stage] || stage.stage);
  }

  function renderTaskSummary() {
    const candidate = chosenCandidate();
    $("#enhancement-task").hidden = !candidate;
    if (!candidate) return;
    setContent($("#enhancement-task"),
      node("h3", {}, candidate.fields.title),
      node("p", { class: "candidate-meta" }, stageBadge(), " ", candidateStatusNames[candidate.status], " · ", candidate.characteristic.name, " · ",
        node("a", { class: "text-action", href: "#mining?environment=" + encoded(candidate.environment_id) }, "Open in Task mining")),
      candidate.fields.assignment && summaryWithDetails(candidate.fields.assignment));
  }

  function enhanceBlocker() {
    if (!candidateId()) return "Choose a task idea first.";
    if (!enhancementAvailable) return "Task enhancement isn't set up on this server yet.";
    if (!modelAvailable) return "No AI model connected. Earlier results are below.";
    if (enhancements.some(enhancementIsActive)) return "Already running for this task idea.";
    return "";
  }

  function renderEnhanceControl() {
    const blocker = enhanceBlocker();
    $("#enhancement-start").disabled = Boolean(blocker);
    $("#enhancement-start").lastChild.textContent = enhancements.length ? " Enhance again" : " Enhance";
    $("#enhancement-note").textContent = blocker || "Takes a few minutes.";
  }

  /* ---- Rendering: an enhancement ---- */

  function renderResult() {
    const enhancement = shownEnhancement();
    if (!candidateId()) return setContent($("#enhancement-result"));
    if (!enhancementAvailable) return setContent($("#enhancement-result"), emptyPanel("Task enhancement isn't available on this server yet. Once it is, the results will appear here."));
    if (!enhancement) return setContent($("#enhancement-result"), emptyPanel(modelAvailable
      ? "Not enhanced yet. Press Enhance to get a starter kit."
      : "Not enhanced yet. Enhancing needs an AI model, and none is connected."));
    setContent($("#enhancement-result"),
      enhancementHeader(enhancement),
      node("div", { class: "enhancement-layout" },
        node("div", { class: "enhancement-sections" }, sections.map(section => sectionPanel(section, enhancement))),
        node("aside", { class: "enhancement-aside" }, checksPanel(enhancement), historyPanel(enhancement))));
  }

  function emptyPanel(text) {
    return node("section", { class: "panel" }, node("p", { class: "empty" }, text));
  }

  function enhancementHeader(enhancement) {
    const isLatest = enhancement.id === enhancements[0]?.id;
    return node("section", { class: "panel enhancement-header" },
      node("div", { class: "enhancement-header-row" },
        node("div", {}, node("h2", {}, isLatest ? "Latest enhancement" : "Earlier enhancement"),
          node("p", { class: "muted" }, `Made ${formatDate(enhancement.created_at)}`, !isLatest && " · not the latest version")),
        node("div", { class: "enhancement-header-actions" }, confirmedCount(enhancement), markdownLink(enhancement))),
      progressView(enhancement));
  }

  function confirmedCount(enhancement) {
    const suggested = sections.flatMap(section => itemsOf(enhancement, section.key).filter(item => isSuggested(section.key, item)));
    if (!suggested.length) return null;
    const confirmed = suggested.filter(item => isConfirmed(enhancement, item)).length;
    return node("span", { class: "muted" }, `${confirmed} of ${plural(suggested.length, "suggestion")} confirmed`);
  }

  function markdownLink(enhancement) {
    return node("a", { class: "text-action", href: `/api/enhancements/${encoded(enhancement.id)}.md`, download: true }, "Download as Markdown", icon("down"));
  }

  function sectionSummary(section, state) {
    if (state.status !== "done") return null;
    const count = (state.items || []).length;
    return count ? plural(count, section.noun, section.plural) : "Nothing suggested.";
  }

  function progressView(enhancement) {
    const finishedCleanly = enhancement.status === "completed";
    if (finishedCleanly) return null;
    const canRetry = ["partial", "failed"].includes(enhancement.status);
    const error = node("p", { class: "form-error", role: "alert", hidden: true });
    const retry = canRetry ? button("Retry failed sections", "secondary", "refresh") : null;
    if (retry) retry.disabled = !modelAvailable;
    retry?.addEventListener("click", async () => {
      retry.disabled = true; showError(error, "");
      try { await retryEnhancement(enhancement); } catch (failure) { showError(error, failure.message); retry.disabled = false; }
    });
    return node("div", { class: "run-progress" },
      node("div", { class: "run-head" }, runBadge(enhancement.status), node("span", { class: "muted" }, `Updated ${formatDate(enhancement.updated_at || enhancement.created_at)}`)),
      enhancement.error && node("p", { class: "form-error" }, enhancement.error),
      node("ol", { class: "run-steps" }, sections.map(section => {
        const state = sectionState(enhancement, section.key);
        return node("li", { class: "step-" + state.status },
          node("span", { class: "step-state" }, stepStatusNames[state.status] || state.status),
          node("div", {}, node("strong", {}, section.title),
            state.error && node("p", { class: "step-error" }, state.error),
            sectionSummary(section, state) && node("p", { class: "muted" }, sectionSummary(section, state))));
      })),
      canRetry && node("div", { class: "run-actions" }, retry, node("span", { class: "muted" }, modelAvailable
        ? "Finished sections keep their results." : "Retrying needs an AI model, and none is connected.")),
      error);
  }

  const sectionState = (enhancement, key) => enhancement.sections?.[key] || { status: "pending", items: [] };
  const itemsOf = (enhancement, key) => sectionState(enhancement, key).items || [];
  const isConfirmed = (enhancement, item) => Boolean(enhancement.confirmed?.[item.id]);

  // Only what the model proposed without a source needs a person to confirm it. Systems with a cited product are backed.
  function isSuggested(sectionKey, item) {
    if (item.basis) return item.basis === "suggested";
    if (sectionKey === "systems") return !(item.products || []).some(product => product.basis === "cited");
    return true;
  }

  function sectionPanel(section, enhancement) {
    const state = sectionState(enhancement, section.key);
    const items = state.items || [];
    return node("section", { class: "panel enhancement-section", id: "enhancement-section-" + section.key },
      node("div", { class: "panel-head" }, node("div", {}, node("h2", {}, section.title), node("p", {}, section.intro))),
      state.status === "failed" && node("p", { class: "enhancement-section-note form-error" },
        "This section didn't finish. ", state.error, " Use “Retry failed sections” above to try again."),
      state.status !== "done" && state.status !== "failed" && node("p", { class: "empty" }, sectionStateNames[state.status] || state.status),
      state.status === "done" && !items.length && node("p", { class: "empty" }, "Nothing suggested for this section."),
      items.length > 0 && node("div", { class: "enhancement-items" }, items.map(item => section.render(item, enhancement))));
  }

  /* An item's title and key badges, then its one-line summary with the rest behind "Show details". */
  function itemCard(sectionKey, item, enhancement, heading, badges, ...body) {
    const suggested = isSuggested(sectionKey, item);
    const confirmed = isConfirmed(enhancement, item);
    return node("article", { class: "enhancement-item" + (suggested ? confirmed ? " is-confirmed" : " is-suggested" : ""), id: "enhancement-item-" + item.id },
      node("div", { class: "enhancement-item-head" }, node("h3", {}, heading), badges,
        suggested ? [basisTag(confirmed), confirmToggle(enhancement, item, confirmed)] : pill("Has a source", "good")),
      body);
  }

  function basisTag(confirmed) {
    return confirmed ? node("span", { class: "basis-pill tone-good" }, "Confirmed")
      : node("span", { class: "basis-pill tone-suggested", title: "Suggested by the model. Confirm it once you've checked it." }, "Suggested");
  }

  function confirmToggle(enhancement, item, confirmed) {
    const toggle = actionButton(confirmed ? "Undo confirm" : "Confirm", () => setConfirmed(enhancement, item, !confirmed), "secondary small confirm-toggle");
    toggle.setAttribute("aria-pressed", String(confirmed));
    toggle.title = confirmed ? "Mark as a suggestion again" : "You've checked this suggestion and it holds up";
    return toggle;
  }

  /* A definition list of the pairs that have a value. */
  function details(pairs) {
    const shown = pairs.filter(([, value]) => isRenderable(value) && value !== "" && !(Array.isArray(value) && !value.length));
    return shown.length > 0 && node("dl", { class: "candidate-fields" }, shown.map(([label, value]) => [node("dt", {}, label), node("dd", {}, value)]));
  }

  function pill(text, tone) {
    return node("span", { class: "basis-pill tone-" + tone }, text);
  }

  function systemItem(item, enhancement) {
    const operations = access => (item.operations || []).filter(operation => operation.access === access).map(operation => operation.name).join(", ");
    return itemCard("systems", item, enhancement, item.name, null,
      summaryWithDetails(item.purpose, details([
        ["Real products like it", productList(item.products)],
        ["Data standard", item.standard],
        ["How to mock it", item.mock_approach],
        ["The agent can read", operations("read")],
        ["The agent can change", operations("write")],
        ["Covers the task's tools", listText(item.covers_tools)],
        ["Backed by", factsLink(item.finding_ids, enhancement)],
      ])));
  }

  function productList(products = []) {
    return products.length > 0 && node("ul", { class: "product-list" }, products.map(product => node("li", {},
      product.url ? externalLink(product.url, product.name) : product.name, " ",
      product.basis === "cited" ? pill("Has a source", "good") : pill("Suggested", "suggested"),
      product.url_status && product.url_status !== "ok" && badge(linkChecks, product.url_status))));
  }

  function factsLink(findingIds, enhancement) {
    const count = asList(findingIds).length;
    return count > 0 && node("a", { class: "text-action", href: `#environments?id=${encoded(enhancement.environment_id)}&tab=facts` },
      plural(count, "fact") + " in What we know");
  }

  function personItem(item, enhancement) {
    return itemCard("people", item, enhancement, item.role, null,
      summaryWithDetails(item.knows, details([
        ["What they know", item.knows],
        ["When they tell the agent", item.reveals_when],
        ["How the agent reaches them", item.channel],
        ["Played by", simulations[item.simulation] || item.simulation],
        ["Stands in for", listText(item.covers_actors)],
      ])));
  }

  // Only what decides whether the data can be used: its licence, and the link when it is broken.
  function dataBadges(item) {
    const verification = item.verification || {};
    return [badge(licenceClasses, verification.licence_class),
      verification.url_status === "broken" && badge(linkChecks, "broken")];
  }

  const licenceSources = { github: "according to GitHub", reported: "as the model reported it" };

  function licenceText(item) {
    const verification = item.verification || {};
    const reported = item.licence_reported && item.licence_reported !== "unknown" ? item.licence_reported : "";
    const licence = "licence" in verification ? verification.licence : githubOf(verification).license_spdx || reported;
    if (!licence || licence === "NOASSERTION") return "Couldn't find one";
    const source = licenceSources[verification.licence_source];
    return source ? `${licence} (${source})` : licence;
  }

  function dataNotes(verification) {
    const notes = [...asList(verification.reasons), ...asList(verification.warnings), githubOf(verification).error];
    return notes.filter(Boolean);
  }

  function dataItem(item, enhancement) {
    const verification = item.verification || {};
    const github = githubOf(verification);
    const moved = verification.url_status === "redirected" && verification.final_url;
    const notes = dataNotes(verification);
    return itemCard("data", item, enhancement, item.url ? externalLink(item.url, item.name) : item.name, dataBadges(item),
      summaryWithDetails(item.use, [details([
        ["What it's for", item.use],
        ["Limits", item.limits],
        ["Kind", dataKinds[item.kind] || item.kind],
        ["Licence", licenceText(item)],
        ["Access", accessLevels[item.access] || item.access],
        ["Real or synthetic", dataOrigins[item.synthetic] || item.synthetic],
        ["Link", linkNotes[verification.url_status]],
        ["Now lives at", moved && externalLink(verification.final_url)],
        ["Last updated", github.pushed_at && dateOnly(github.pushed_at)],
        ["Archived", github.archived && "Yes, on GitHub"],
      ]),
      notes.length > 0 && node("ul", { class: "run-warning-list" }, notes.map(note => node("li", {}, note)))]));
  }

  function artifactItem(item, enhancement) {
    const system = itemsOf(enhancement, "systems").find(candidate => candidate.id === item.system_id);
    const card = itemCard("artifacts", item, enhancement, item.title,
      item.carries_circumstance && pill("Holds the tricky situation", "key"),
      summaryWithDetails(item.description, details([
        ["Kind", artifactTypes[item.type] || item.type],
        ["Kept in", system ? itemLink(enhancement, system.id) : item.system_id]])));
    if (item.carries_circumstance) card.classList.add("carries-circumstance");
    return card;
  }

  /* ---- Rendering: checks and history ---- */

  function findItem(enhancement, itemId) {
    for (const section of sections) {
      const item = itemsOf(enhancement, section.key).find(candidate => candidate.id === itemId);
      if (item) return { section, item };
    }
    return null;
  }

  function revealItem(itemId) {
    const target = document.getElementById("enhancement-item-" + itemId);
    if (!target) return;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.classList.add("highlight");
    setTimeout(() => target.classList.remove("highlight"), 1800);
  }

  // A button, not a hash link: the hash names the page, so an in-page anchor would navigate away.
  function itemLink(enhancement, itemId) {
    const found = findItem(enhancement, itemId);
    if (!found) return node("span", { class: "muted" }, itemId);
    const link = node("button", { type: "button", class: "link-button" }, found.section.label(found.item) || itemId);
    link.addEventListener("click", () => revealItem(itemId));
    return link;
  }

  const checkName = check => checkNames[check.key] || check.title || check.key;

  function checkRow(enhancement, check) {
    const ids = asList(check.item_ids);
    return node("li", { class: "enhancement-check " + (check.ok ? "check-ok" : "check-attention") },
      node("strong", {}, checkName(check)),
      summaryWithDetails(check.message,
        ids.length > 0 && node("p", { class: "check-items" }, ids.map((id, index) => [index > 0 && ", ", itemLink(enhancement, id)]))));
  }

  function checkSummary(enhancement, checks, failing) {
    if (!checks.length) return enhancementIsActive(enhancement) ? "Checks run once the sections are done." : "No checks were run.";
    if (!failing.length) return `All ${checks.length} checks OK`;
    return `${checks.length - failing.length} of ${checks.length} checks OK · ${failing.length} need${failing.length === 1 ? "s" : ""} attention`;
  }

  /* One summary line and the failing checks; the passed ones sit behind a toggle. */
  function checksPanel(enhancement) {
    const checks = enhancement.checks || [];
    const failing = checks.filter(check => !check.ok);
    const passed = checks.filter(check => check.ok);
    const list = items => node("ul", { class: "enhancement-check-list" }, items.map(check => checkRow(enhancement, check)));
    return node("section", { class: "panel enhancement-checks" },
      node("div", { class: "panel-head" }, node("div", {}, node("h2", {}, "Checks"), node("p", {}, "Worked out by code, not the model."))),
      node("p", { class: "enhancement-check-summary" + (failing.length ? " has-failures" : "") }, checkSummary(enhancement, checks, failing)),
      failing.length > 0 && list(failing),
      passed.length > 0 && node("details", { class: "enhancement-passed-checks" },
        node("summary", {}, `Show ${plural(passed.length, "passed check")}`), list(passed)));
  }

  function historyRow(enhancement) {
    const isShown = enhancement.id === shownId;
    const view = button(isShown ? "Showing" : "View", "secondary small");
    view.disabled = isShown;
    view.addEventListener("click", () => { shownId = enhancement.id; renderResult(); window.scrollTo({ top: $("#enhancement-result").offsetTop - 20 }); });
    return node("li", { class: "enhancement-history-row" + (isShown ? " current" : "") },
      node("div", {}, node("span", {}, formatDate(enhancement.created_at)), " ", runBadge(enhancement.status)),
      node("div", { class: "enhancement-history-actions" }, view, markdownLink(enhancement)));
  }

  function historyPanel() {
    if (enhancements.length < 2) return null;
    const list = node("ul", { class: "enhancement-history" });
    appendCollapsed(list, enhancements, historyRow, 5);
    return node("section", { class: "panel" },
      node("div", { class: "panel-head" }, node("div", {}, node("h2", {}, "All enhancements"),
        node("p", {}, `${plural(enhancements.length, "version")}, newest first.`))),
      list);
  }

  /* ---- Events and routing ---- */

  $("#enhancement-environment").addEventListener("change", () => { $("#enhancement-candidate").value = ""; rememberChoice(); chooseEnvironment(); });
  $("#enhancement-candidate").addEventListener("change", () => { rememberChoice(); showError($("#enhancement-error"), ""); chooseCandidate(); });
  $("#enhancement-start").addEventListener("click", startEnhancement);

  function route() {
    if (!isOpen()) { stopWatching(); return; }
    open();
  }
  window.addEventListener("hashchange", route);
  route();
})();
