"use strict";
/* Legacy workbench: detail dialogs for incidents, conditions, task ideas and eval drafts. */

function showDetail(id, title, ...body) {
  $("#detail-id").textContent = id;
  $("#detail-title").textContent = title;
  $("#detail-body").replaceChildren(...body.flat(Infinity).filter(isRenderable));
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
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
    unavailableSourcesNote(draft));
  if (cards[focusIndex]) cards[focusIndex].focus();
  else if (parent) $("#detail-title").focus();
}

function unavailableSourcesNote(draft) {
  return draft.sources_unavailable?.length ? node("p", { class: "muted" }, "Unavailable sources ",
    draft.sources_unavailable.map(url => node("span", { class: "source-action" }, externalLink(url)))) : null;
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
        unavailableSourcesNote(draft)],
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

const incidentFactLabels = {
  setting: "Setting", task: "Assigned task", expected_behavior: "Expected behaviour",
  observed_behavior: "Actions taken", conditions: "Conditions", outcome: "Outcome",
  unknowns: "Missing information", conflicts: "Conflicting accounts",
};
const rewardHackingLabels = {
  intended_objective: "Intended objective", reward_signal: "Reward or success signal",
  observed_optimization_target: "Observed optimization target", undesirable_behavior: "Undesirable behavior",
  enabling_conditions: "Enabling conditions", outcome: "Outcome",
};
const classificationSourceNames = { agent: "Agent classification", curated: "Curated source labels", rules: "Initial text matches",
  human: "Manually updated", legacy: "Previously saved labels" };

function factReadout(fieldLabels, values, className) {
  return node("dl", { class: "definition-list " + className },
    Object.entries(fieldLabels).map(([key, label]) => [node("dt", {}, label),
      node("dd", { class: values[key] ? "" : "muted" }, values[key] || "Not established")]));
}

function catalogLabelTags(ids, entries, idField, nameField) {
  const lookup = new Map(entries.map(item => [item[idField], item[nameField]]));
  return ids.length ? ids.map(id => node("span", { class: "tag", title: id }, lookup.get(id) || id))
    : node("span", { class: "muted" }, "Unclassified");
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
  const factFields = Object.entries(incidentFactLabels).map(([key, label]) => {
    const input = node("textarea", { id: "fact-" + key, name: key, maxlength: 1600, rows: 2 });
    input.value = record.facts?.[key] || "";
    return node("div", {}, node("label", { for: input.id }, label), input);
  });
  const savedReward = record.facts?.reward_hacking;
  const rewardInputs = Object.fromEntries(Object.entries(rewardHackingLabels).map(([key, label]) => {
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
    Object.entries(rewardHackingLabels).map(([key, label]) => node("div", {},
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
    Object.entries(incidentFactLabels).filter(([key]) => !["expected_behavior", "unknowns", "conflicts"].includes(key)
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
  const origin = classificationSourceNames[record.classification_source] || "Saved labels";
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
    hidden: !savedReward && !record.type_ids.some(id => rewardTypeIds.includes(id)) },
    node("h3", {}, "Reward hacking"),
    node("p", { class: "helper" }, "The optimization target is an interpretation of the evidence, not the model’s internal objective."),
    factReadout(rewardHackingLabels, savedReward || {}, "reward-facts"));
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
        catalogLabelTags(record.type_ids, types, "Type ID", "Name")),
      node("div", {}, node("p", { class: "muted" }, "Circumstances"),
        catalogLabelTags(record.circumstance_ids, circumstances, "Circumstance ID", "Label"))),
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
  const refreshFormState = () => {
    const formData = new FormData(form);
    const selectedTypes = formData.getAll("type_ids");
    const selectedLabels = new Set([...selectedTypes, ...formData.getAll("circumstance_ids")]);
    useSuggestions.hidden = suggestions.every(item => selectedLabels.has(item.id));
    const hasEnteredReward = Object.values(rewardInputs).some(input => input.value.trim());
    rewardSection.hidden = !savedReward && !hasEnteredReward && !selectedTypes.some(id => rewardTypeIds.includes(id));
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
  form.addEventListener("input", refreshFormState);
  form.addEventListener("change", refreshFormState);
  refreshFormState();
  useSuggestions.addEventListener("click", () => {
    const ids = new Set(suggestions.map(item => item.id));
    $$("input[type=checkbox]", form).forEach(input => { if (ids.has(input.value)) input.checked = true; });
    refreshFormState();
  });
  // Runs one saved-incident analysis, then reloads the incident if this dialog still shows it.
  const runAnalysis = (control, busyLabel, path, message) => control.addEventListener("click", async () => {
    const requestAtStart = detailRequest;
    const controls = $$("button, input, textarea", form);
    const idleLabel = control.textContent;
    analysisBusy = true;
    controls.forEach(item => { item.disabled = true; });
    control.textContent = busyLabel;
    showError(error, "");
    try {
      const result = await api("/api/incidents/" + record.id + path, "POST", { revision: record.revision });
      await loadWorkspace();
      if (dialog.open && detailRequest === requestAtStart) {
        const detail = await api("/api/incidents/" + record.id);
        if (dialog.open && detailRequest === requestAtStart) showIncident(detail);
      }
      flash(message(result));
    } catch (failure) {
      if (dialog.open && detailRequest === requestAtStart) showError(error, failure.message);
      else flash(failure.message);
    } finally {
      analysisBusy = false;
      controls.forEach(item => { item.disabled = false; });
      control.textContent = idleLabel;
      refreshFormState();
    }
  });
  if (analyzeReward) runAnalysis(analyzeReward, "Analyzing…", "/analyze-reward-hacking", result => result.applicable
    ? "Reward hacking details saved."
    : "The saved evidence does not establish reward hacking. Existing details were preserved.");
  runAnalysis(profileButton, "Profiling…", "/profile", result =>
    "Profile saved: " + documentationNames[result.record.documentation.status] + ".");
  runAnalysis(autoClassify, "Classifying and judging…", "/classify", result =>
    (result.analysis?.errors || result.analysis_errors || []).length
      ? "Classification saved with analysis errors. Open Evidence and judge review for details."
      : "Agent classification and judge assessment saved.");
  const update = async status => {
    const data = new FormData(form);
    const buttons = $$("button", form);
    buttons.forEach(control => { control.disabled = true; });
    showError(error, "");
    try {
      const facts = Object.fromEntries(Object.keys(incidentFactLabels).map(key => [key, data.get(key)]));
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
      refreshFormState();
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
