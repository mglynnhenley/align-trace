"use strict";
/* The "Interviews" tab: record an expert interview, extract facts from its transcript, and confirm the answers it
   suggests. Only the expert's role is shown outside this tab. Relies on core.js, knowledge.js and questions.js. */

const interviewsTab = (() => {
  const consentNames = { role_only: "Role only", named: "Named, with consent" };
  const statusNames = { saved: "Facts not extracted yet", extracted: "Facts extracted", error: "Extraction failed" };
  let interviews = null;   // null until loaded; [] when there are none.
  let available = true;     // false while the interview endpoints do not exist yet.
  let loadedFor = "";
  let detail = null;

  const today = () => new Date().toISOString().slice(0, 10);
  const encoded = id => encodeURIComponent(id);

  async function loadInterviews(environmentId) {
    const result = await apiIfAvailable(`/api/environments/${encoded(environmentId)}/interviews`);
    available = result !== null;
    interviews = result ? listOf(result) : [];
    loadedFor = environmentId;
    if (detail && !interviews.some(interview => interview.id === detail.id)) detail = null;
  }

  // The list endpoint may return a bare list or {interviews: [...]}.
  const listOf = result => Array.isArray(result) ? result : result.interviews || [];

  function attributionText(attribution = {}) {
    return [attribution.role, attribution.organisation_type,
      attribution.years_in_role && plural(Number(attribution.years_in_role), "year") + " in role", attribution.jurisdiction]
      .filter(Boolean).join(" · ");
  }

  function field(id, label, control, { optional = true, hint = "" } = {}) {
    control.id = id;
    return [node("label", { for: id }, label, optional && node("span", { class: "optional" }, "Optional")), control,
      hint && node("p", { class: "helper" }, hint)];
  }

  function consentChoice(form) {
    const option = (value, label) => node("label", { class: "check-option" },
      node("input", { type: "radio", name: "consent", value, checked: value === "role_only" || null }), label);
    const name = node("div", { class: "consent-name", hidden: true },
      field("interview-name", "Name", node("input", { name: "name", maxlength: 200 }), { optional: false, hint: "Kept with the interview only. Everywhere else shows the role." }));
    form.addEventListener("change", event => {
      if (event.target.name === "consent") name.hidden = event.target.value !== "named";
    });
    return [node("fieldset", { class: "choice-group" }, node("legend", {}, "Consent"),
      option("role_only", "Role only: don't record their name"), option("named", "Named: they agreed to be named")), name];
  }

  function interviewBody(form) {
    const value = name => form.elements[name].value.trim();
    const consent = form.elements.consent.value;
    const years = value("years_in_role");
    return {
      attribution: { role: value("role"), organisation_type: value("organisation_type"),
        years_in_role: years ? Number(years) : null, jurisdiction: value("jurisdiction") },
      consent, ...(consent === "named" ? { name: value("name") } : {}),
      date: value("date"), transcript: form.elements.transcript.value,
      ...(value("guide_id") ? { guide_id: value("guide_id") } : {}),
    };
  }

  function guideChoices() {
    const guides = guidesTab.knownGuides();
    return [["", guides.length ? "None" : "No guides prepared yet"], ...guides.map(guide => [guide.id, guidesTab.guideName(guide)])];
  }

  function interviewForm(context) {
    const error = node("p", { class: "form-error", role: "alert", hidden: true });
    const form = node("form", { class: "stacked-form interview-form" });
    form.append(
      ...field("interview-role", "Role", node("input", { name: "role", maxlength: 300, required: true, placeholder: "Harbour master" }), { optional: false }),
      ...field("interview-organisation", "Organisation type", node("input", { name: "organisation_type", maxlength: 300, placeholder: "Port authority" })),
      node("div", { class: "form-row" },
        node("div", {}, ...field("interview-years", "Years in role", node("input", { name: "years_in_role", type: "number", min: 0, max: 80 }))),
        node("div", {}, ...field("interview-jurisdiction", "Jurisdiction", node("input", { name: "jurisdiction", maxlength: 200, placeholder: "UK" }))),
        node("div", {}, ...field("interview-date", "Date", node("input", { name: "date", type: "date", value: today(), required: true }), { optional: false }))),
      ...consentChoice(form),
      ...field("interview-guide", "Interview guide used", selectControl(guideChoices(), "", { name: "guide_id" })),
      ...field("interview-transcript", "Transcript", node("textarea", { name: "transcript", rows: 10, required: true, placeholder: "Paste the transcript. Timestamps like [00:12:30] help link facts back to the moment they were said." }), { optional: false }),
      error,
      node("div", { class: "form-footer" }, node("span", { class: "muted" }, "Only the role is shown elsewhere."),
        node("button", { class: "button primary", type: "submit" }, "Save interview")));
    form.addEventListener("submit", async event => {
      event.preventDefault(); showError(error, "");
      const submit = $("button[type=submit]", form); submit.disabled = true;
      try {
        const created = await api(`/api/environments/${encoded(context.environment.id)}/interviews`, "POST", interviewBody(form));
        await loadInterviews(context.environment.id);
        detail = created;
        flash("Interview saved.");
        context.rerender();
      } catch (failure) { showError(error, failure.message); submit.disabled = false; }
    });
    return form;
  }

  async function openInterview(id, context) {
    detail = await api("/api/interviews/" + encoded(id));
    context.rerender();
  }

  function interviewRow(interview, context) {
    const open = actionButton(detail?.id === interview.id ? "Shown below" : "Open", () => openInterview(interview.id, context));
    open.disabled = detail?.id === interview.id;
    const facts = interview.status === "extracted" && interview.finding_ids && plural(interview.finding_ids.length, "fact");
    return node("li", { class: "interview-row" + (detail?.id === interview.id ? " current" : "") },
      node("div", {}, node("strong", {}, interview.attribution_text || attributionText(interview.attribution) || "Expert"),
        node("p", { class: "muted" }, [interview.date, consentNames[interview.consent], statusNames[interview.status], facts,
          interview.transcript_characters && `${interview.transcript_characters.toLocaleString()} characters of transcript`].filter(Boolean).join(" · "))),
      open);
  }

  async function extractFacts(context) {
    try {
      detail = await api(`/api/interviews/${encoded(detail.id)}/extract`, "POST", {});
    } catch (failure) {
      if (failure.status === 503) throw new Error("No model is connected, so facts can't be extracted yet.");
      if (failure.status === 502) await openInterview(detail.id, context);
      throw failure;
    }
    await knowledgeBase.load(context.environment.id);
    await loadInterviews(context.environment.id);
    flash(`${plural((detail.findings || []).length, "fact")} from this interview.`);
    context.rerender();
  }

  // The index of a suggested answer within its question, matched by fact and resolution when the server omits it.
  function answerIndex(question, suggestion) {
    if (Number.isInteger(suggestion.answer_index)) return suggestion.answer_index;
    return question.answers.findIndex(answer => answer.finding_id === suggestion.finding_id && answer.resolution === suggestion.resolution);
  }

  function suggestionView(suggestion, context) {
    const question = knowledgeBase.question(suggestion.question_id);
    const index = question ? answerIndex(question, suggestion) : -1;
    if (index === -1) {
      return node("li", { class: "answer suggested" }, node("p", {}, suggestion.question_text || "Question " + suggestion.question_id),
        node("p", { class: "muted" }, "This question is no longer in the list."));
    }
    return node("li", { class: "suggestion" }, node("p", { class: "suggestion-question" }, node("strong", {}, "Question: "), question.text),
      node("ul", { class: "answer-list" }, answerView(question, question.answers[index], index, context.rerender)));
  }

  function findingsOf(current) {
    return (current.findings || []).map(finding => knowledgeBase.finding(finding.id) || finding);
  }

  function interviewDetail(context) {
    const extract = actionButton("Extract facts", () => extractFacts(context), "primary");
    extract.disabled = !context.modelAvailable;
    const findings = findingsOf(detail);
    const suggestions = detail.suggested_answers || [];
    return node("section", { class: "interview-detail", "aria-label": "Interview" },
      node("div", { class: "environment-head" },
        node("div", {}, node("p", { class: "mono muted" }, detail.id), node("h4", {}, detail.attribution_text || attributionText(detail.attribution) || "Expert interview"),
          node("p", { class: "muted" }, [detail.date, consentNames[detail.consent], statusNames[detail.status],
            detail.consent === "named" && detail.name && "Name: " + detail.name].filter(Boolean).join(" · "))),
        node("div", { class: "environment-actions" }, extract)),
      !context.modelAvailable && node("p", { class: "helper" }, "Connect the model provider on the server to extract facts from the transcript."),
      detail.status === "error" && detail.error && node("p", { class: "form-error" }, "The last extraction failed: " + detail.error),
      node("details", { class: "context" }, node("summary", {}, "Transcript"), node("pre", { class: "transcript" }, detail.transcript || "")),
      node("h4", {}, "Facts from this interview"),
      findings.length ? node("div", { class: "fact-list" }, findings.map(finding => factCard(finding, context.rerender)))
        : node("p", { class: "empty" }, "No facts extracted yet."),
      node("h4", {}, "Suggested answers to confirm"),
      suggestions.length ? node("ul", { class: "suggestion-list" }, suggestions.map(suggestion => suggestionView(suggestion, context)))
        : node("p", { class: "empty" }, "None yet. After extraction, answers this interview suggests for open questions appear here."));
  }

  function renderLoaded(container, context) {
    if (!available) {
      container.replaceChildren(node("p", { class: "privacy-note" }, "Only the role is shown elsewhere."),
        node("p", { class: "empty" }, "Interviews aren't available on this server yet."));
      return;
    }
    setContent(container,
      node("p", { class: "muted section-intro" }, "Record what experts tell you. Facts come from their exact words, with the time they were said, and join What we know."),
      node("p", { class: "privacy-note" }, "Only the role is shown elsewhere."),
      node("details", { class: "context add-interview", open: !interviews.length || null }, node("summary", {}, "Add an interview"), interviewForm(context)),
      node("h4", {}, `Interviews (${interviews.length})`),
      interviews.length ? node("ul", { class: "interview-list" }, interviews.map(interview => interviewRow(interview, context)))
        : node("p", { class: "empty" }, "No interviews yet."),
      detail && interviewDetail(context));
  }

  async function render(container, context) {
    if (loadedFor !== context.environment.id) {
      detail = null;
      container.replaceChildren(node("p", { class: "empty" }, "Loading interviews…"));
      try { await Promise.all([loadInterviews(context.environment.id), guidesTab.preload(context.environment.id)]); }
      catch (failure) { container.replaceChildren(node("p", { class: "empty", role: "alert" }, "Could not load interviews. " + failure.message)); return; }
      if (!context.isCurrent("interviews")) return;
    }
    renderLoaded(container, context);
  }

  const count = environmentId => loadedFor === environmentId && interviews ? interviews.length : null;

  return { render, count };
})();
