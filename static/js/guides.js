"use strict";
/* The "Interview guides" tab: prepare a getting-to-know-the-place interview, or a task-check interview for 2–4
   shortlisted task ideas, then read or download the guide. Relies on core.js and knowledge.js. */

const guidesTab = (() => {
  const guideNames = { orientation: "Getting-to-know-the-place interview", validation: "Task-check interview" };
  const minimumTasks = 2;
  const maximumTasks = 4;
  let guides = [];
  let available = true;
  let loadedFor = "";
  let shown = null;
  let chosen = new Set();

  const encoded = id => encodeURIComponent(id);
  const listOf = result => Array.isArray(result) ? result : result.guides || [];
  const guideName = guide => `${guide.title || guideNames[guide.type] || guide.type} · version ${guide.version}`;
  const shortlisted = () => knowledgeBase.candidates.filter(candidate => candidate.status === "shortlisted");

  async function preload(environmentId) {
    if (loadedFor === environmentId) return;
    const result = await apiIfAvailable(`/api/environments/${encoded(environmentId)}/guides`);
    available = result !== null;
    guides = result ? listOf(result) : [];
    shown = null;
    chosen = new Set();
    loadedFor = environmentId;
  }

  async function prepare(context, body) {
    const guide = await api(`/api/environments/${encoded(context.environment.id)}/guides`, "POST", body);
    guides = [guide, ...guides.filter(existing => existing.id !== guide.id)];
    shown = guide;
    chosen = new Set();
    flash(guideNames[guide.type] + " prepared.");
    context.rerender();
  }

  async function show(id, context) {
    shown = await api("/api/guides/" + encoded(id));
    context.rerender();
  }

  function orientationCard(context) {
    return node("section", { class: "guide-card" },
      node("h4", {}, "Prepare a getting-to-know-the-place interview"),
      node("p", { class: "muted" }, "For a first conversation with someone who does the work. Walk through the work, ask how they spot trouble and work smart, go through one real incident, then the open questions that matter most."),
      actionButton("Prepare guide", () => prepare(context, { type: "orientation" }), "primary"));
  }

  function taskChoice(candidate, rerender) {
    const box = node("input", { type: "checkbox", checked: chosen.has(candidate.id) || null });
    box.addEventListener("change", () => { if (box.checked) chosen.add(candidate.id); else chosen.delete(candidate.id); rerender(); });
    return node("label", { class: "check-option" }, box, node("span", {}, candidate.fields.title));
  }

  function validationCard(context) {
    const candidates = shortlisted();
    const count = [...chosen].filter(id => candidates.some(candidate => candidate.id === id)).length;
    const prepareButton = actionButton("Prepare guide", () => prepare(context, { type: "validation", candidate_ids: [...chosen] }), "primary");
    prepareButton.disabled = count < minimumTasks || count > maximumTasks;
    return node("section", { class: "guide-card" },
      node("h4", {}, "Prepare a task-check interview"),
      node("p", { class: "muted" }, "An expert reads each task idea cold, before we say which behaviour we are studying, rates how realistic it is, and only then hears what we are looking for."),
      candidates.length < minimumTasks
        ? node("p", { class: "empty" }, "Shortlist at least two task ideas first. ",
          node("a", { href: "#mining?environment=" + encoded(context.environment.id) }, "Go to task mining"))
        : [node("p", { class: "helper" }, `Choose ${minimumTasks} to ${maximumTasks} shortlisted task ideas · ${count} chosen`),
          node("div", { class: "check-grid" }, candidates.map(candidate => taskChoice(candidate, context.rerender))),
          prepareButton]);
  }

  const candidateTitle = id => knowledgeBase.candidate(id)?.fields.title || id;

  // The task idea a section is about, when every prompt in it concerns the same one.
  function sectionCandidate(section) {
    const ids = new Set((section.prompts || []).map(prompt => prompt.candidate_id || ""));
    const [only] = ids;
    return ids.size === 1 && only ? only : "";
  }

  function promptExtras(prompt, sectionCandidateId) {
    return [
      prompt.candidate_id && prompt.candidate_id !== sectionCandidateId && node("span", { class: "tag" }, shorten(candidateTitle(prompt.candidate_id), 60)),
      prompt.question_id && node("span", { class: "tag" }, "Open question"),
      prompt.checklist_key && node("span", { class: "tag" }, "Rate 1–5"),
    ];
  }

  function sectionView(section, guide) {
    const reveal = guide.type === "validation" && /reveal/.test(section.key);
    const candidateId = sectionCandidate(section);
    return node("section", { class: "guide-section" + (reveal ? " guide-reveal" : "") },
      reveal && node("p", { class: "guide-callout" }, "Only now say which behaviour we are studying."),
      node("h5", {}, section.title),
      candidateId && node("p", { class: "muted guide-task" }, "Task idea: " + candidateTitle(candidateId)),
      node("ol", {}, (section.prompts || []).map(prompt => node("li", {}, prompt.text, " ", promptExtras(prompt, candidateId)))));
  }

  function guideView(guide) {
    return node("article", { class: "guide-view" },
      node("div", { class: "environment-head" },
        node("div", {}, node("h4", {}, guideName(guide)), node("p", { class: "muted" }, "Prepared " + formatDate(guide.created_at))),
        node("a", { class: "button secondary", href: `/api/guides/${encoded(guide.id)}.md`, download: "" }, icon("down"), "Download as Markdown")),
      guide.type === "validation" && node("p", { class: "guide-callout" },
        "Read each task to the expert cold. Don't say which behaviour we are studying until the reveal section, so their first reaction tests whether the task feels real."),
      (guide.sections || []).map(section => sectionView(section, guide)));
  }

  function guideRow(guide, context) {
    const current = shown?.id === guide.id;
    const open = actionButton(current ? "Shown below" : "Open", () => show(guide.id, context));
    open.disabled = current;
    return node("li", { class: "interview-row" + (current ? " current" : "") },
      node("div", {}, node("strong", {}, guideName(guide)), node("p", { class: "muted" }, formatDate(guide.created_at))), open);
  }

  function renderLoaded(container, context) {
    if (!available) {
      container.replaceChildren(node("p", { class: "empty" }, "Interview guides aren't available on this server yet."));
      return;
    }
    setContent(container,
      node("p", { class: "muted section-intro" }, "Guides are put together from what we know and the open questions. Print or download one before the interview."),
      node("div", { class: "guide-cards" }, orientationCard(context), validationCard(context)),
      node("h4", {}, `Prepared guides (${guides.length})`),
      guides.length ? node("ul", { class: "interview-list" }, guides.map(guide => guideRow(guide, context))) : node("p", { class: "empty" }, "None yet."),
      shown && guideView(shown));
  }

  async function render(container, context) {
    if (loadedFor !== context.environment.id) {
      container.replaceChildren(node("p", { class: "empty" }, "Loading guides…"));
      try { await preload(context.environment.id); }
      catch (failure) { container.replaceChildren(node("p", { class: "empty", role: "alert" }, "Could not load guides. " + failure.message)); return; }
      if (!context.isCurrent("guides")) return;
    }
    renderLoaded(container, context);
  }

  const knownGuides = () => guides;

  return { render, preload, knownGuides, guideName };
})();
