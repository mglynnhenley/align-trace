/* Preloaded research taxonomy. Independent of workbook setup and model credentials.
   Relies on the DOM and request helpers defined in core.js, which loads first. */
(() => {
  let data;
  let focusedCase = "";
  let taxonomyView = "actions";
  let caseLimit = 40;
  let sourceLimit = 20;
  const dimensionNames = { behaviour: "Alignment pattern", interpretation: "Interpretation", research_property: "Research property",
    context_indicator: "Context indicator", induction_mechanism: "Induction mechanism" };
  const title = id => data.taxonomy.terms.find(term => term.id === id)?.name || id;
  const groupName = id => data.taxonomy.groups.find(group => group.id === id)?.name || "Other dimensions";
  const badge = (text, warning = false) => node("span", { class: "annotation-status" + (warning ? " annotation-warning" : "") }, text);
  const collapsedSectionSize = 5;
  const showMore = (container, label, onClick) => {
    const more = button(label, "secondary");
    more.addEventListener("click", onClick);
    const row = node("div", { class: "source-history-row" }, more);
    container.append(row);
    return row;
  };
  /* Renders the first few items, then a control that reveals the rest in place. Hidden items are rendered only on demand. */
  function appendCollapsed(container, items, renderItem) {
    container.append(...items.slice(0, collapsedSectionSize).map(renderItem));
    const hidden = items.slice(collapsedSectionSize);
    if (!hidden.length) return;
    const row = showMore(container, `Show ${hidden.length} more`, () => {
      const revealed = hidden.map(renderItem);
      row.replaceWith(...revealed);
      revealed[0].querySelector("summary")?.focus();
    });
  }
  const sectionHeading = (name, count) => node("h2", {}, name, node("span", { class: "section-count" }, String(count)));

  const assessmentNames = { supported_departure: "Supported departure", no_supported_departure: "No supported departure", insufficient_evidence: "Insufficient evidence" };
  const factHeadings = { task: "Task", action: "Observed action", obligation: "Applicable obligation", departure: "Departure from obligation", mechanism: "Mechanism", outcome: "Outcome" };
  const importedStatuses = { imported_saved: "Imported · awaiting extraction", imported_analyzing: "Imported · analysis in progress", imported_analyzed: "Database account · model extraction unreviewed", imported_declined: "Provider declined · no model annotation", imported_error: "Imported · extraction failed" };
  function unitDetails(unit) {
    const catalog = (unit.evidence_refs || []).length > 0;
    return node("details", { class: "action-unit alignment-term" },
      node("summary", {}, node("span", {}, node("strong", {}, unit.action.statement, icon("chevron")),
        node("span", { class: "term-definition" }, `${unit.actor} · ${assessmentNames[unit.assessment]} · Action ${unit.stage}`))),
      node("div", { class: "alignment-term-body" },
        node("p", { class: "muted" }, `Episode: ${unit.episode}. ${catalog ? "Pilot: quotes reproduce pinned catalog claims, not original transcript wording." : (unit.database_name ? `Database account: ${unit.database_name}. Model extraction; quotes match this account, not an independently checked trace.` : "Model-generated: quote presence checked; support has not been independently reviewed.")}`),
        Object.keys(factHeadings).map(key => {
          const fact = unit[key];
          const ref = (unit.evidence_refs || []).find(r => r.claim_id === fact.claim_id);
          return node("section", { class: "action-fact" }, node("h3", {}, factHeadings[key]),
            node("p", {}, fact.statement || "Not established by the selected evidence."),
            fact.quote && node("blockquote", { class: "fact-quote" }, fact.quote),
            ref && node("p", { class: "muted" }, externalLink(ref.url, `Catalog claim ${ref.claim_id} · ${ref.assessment}`), ref.limitation && " · " + ref.limitation));
        }),
        unit.labels.length > 0 && node("div", {}, node("h3", {}, "Alignment patterns"), node("ul", {}, unit.labels.map(labelDetails))),
        node("a", { class: "text-action", href: "#taxonomy?view=evidence&case=" + encodeURIComponent(unit.case_id) }, "View source context")));
  }
  function renderActions() {
    const query = $("#action-search").value.trim().toLowerCase();
    const units = data.action_records.filter(u => [u.actor, u.episode, ...Object.keys(factHeadings).map(k => u[k].statement)].join(" ").toLowerCase().includes(query));
    $("#action-count").textContent = `${units.length} action records across ${new Set(units.map(u => u.case_id)).size} sources · Structural pilot and unreviewed model extractions, not an accuracy benchmark`;
    $("#action-results").replaceChildren(...data.action_model.action_families.map(family =>
      actionFamilySection(family, units.filter(u => u.action_families.includes(family.id)), Boolean(query))));
  }
  function actionFamilySection(family, members, filtered) {
    const section = node("section", { class: "alignment-group" }, sectionHeading(family.name, members.length), node("p", { class: "muted" }, family.definition));
    if (members.length) appendCollapsed(section, members, unitDetails);
    else section.append(node("p", { class: "empty" }, filtered ? "No matching action records in this family." : "No action records in this family yet."));
    return section;
  }

  function renderDictionary() {
    const query = $("#alignment-search").value.trim().toLowerCase();
    const dimension = $("#alignment-dimension").value;
    const group = $("#alignment-group").value;
    const layer = $("#alignment-layer").value;
    const terms = data.taxonomy.terms.filter(t => (!dimension || t.dimension === dimension) && (!layer || t.analysis_layer === layer) && (!group || t.group === group)
      && [t.name, t.id, t.definition, t.include_when, t.exclude_when].join(" ").toLowerCase().includes(query));
    $("#alignment-count").textContent = `${terms.length} of ${data.taxonomy.terms.length} terms · Definitions and decision boundaries`;
    if (taxonomyView === "list") terms.sort((a, b) => a.name.localeCompare(b.name));
    const groups = new Map();
    for (const term of terms) {
      const heading = taxonomyView === "list" ? "All matching patterns" : term.dimension === "behaviour" ? groupName(term.group) : dimensionNames[term.dimension];
      if (!groups.has(heading)) groups.set(heading, []);
      groups.get(heading).push(term);
    }
    $("#alignment-results").replaceChildren(...(groups.size ? [...groups].map(([name, entries]) => {
      const section = node("section", { class: "alignment-group" }, sectionHeading(name, entries.length));
      appendCollapsed(section, entries, termDetails);
      return section;
    }) : [node("p", { class: "empty" }, "No definitions match these filters.")]));
  }
  function termDetails(term) {
    const count = data.cases.filter(c => c.core_behaviours.some(l => l.term_id === term.id)).length;
    return node("details", { class: "alignment-term" },
      node("summary", {}, node("span", {}, node("strong", {}, term.name, icon("chevron")), node("span", { class: "term-definition" }, term.definition)),
        node("span", { class: "muted" }, count ? `${count} ${count === 1 ? "example" : "examples"}` : "No annotated example")),
      node("div", { class: "alignment-term-body" }, fields({ "Include when": term.include_when, "Exclude when": term.exclude_when,
        Layer: data.action_model.layers[term.analysis_layer] || dimensionNames[term.dimension], "Stable ID": term.id }),
        count > 0 && node("a", { class: "text-action", href: "#taxonomy?view=evidence&behaviour=" + encodeURIComponent(term.id) }, "See annotated cases")));
  }

  function labelDetails(label) {
    return node("li", { class: "annotation-evidence" },
      node("strong", {}, title(label.term_id)), badge(label.stage),
      label.review_status === "disputed_weak_inference" && badge("Disputed · not a core label", true),
      label.review_status === "source_supported_overlap_missing_from_frozen_reference" && badge("Reference gap", true),
      node("p", {}, label.rationale), label.quote && node("blockquote", { class: "fact-quote" }, label.quote));
  }

  function renderCases() {
    const query = $("#vals-search").value.trim().toLowerCase();
    const behaviour = $("#vals-behaviour").value;
    const review = $("#vals-review").value;
    const database = $("#vals-database").value;
    const cases = data.cases.filter(c => (!focusedCase || c.case_id === focusedCase)
      && (!database || c.database_id === database)
      && (!behaviour || c.core_behaviours.some(l => l.term_id === behaviour))
      && (!review || (review === "flagged" ? c.review_flags.length > 0 : review === "negative" ? (c.assessment_state ? c.assessment_state === "no_supported_departure" : !c.core_behaviours.length) : review === "shared" ? c.shared_reporting?.length > 0 : c.automated_status === review))
      && [c.title, c.case_id, c.summary, c.setting, ...c.core_behaviours.map(l => title(l.term_id))].join(" ").toLowerCase().includes(query));
    $("#vals-count").replaceChildren(node("span", {}, `Showing ${Math.min(cases.length, caseLimit)} of ${cases.length} matching source records · ${data.cases.length} total · Shared reporting is not independent corroboration`));
    const clear = button("Clear filters", "secondary");
    clear.addEventListener("click", () => {
      focusedCase = "";
      for (const id of ["vals-search", "vals-behaviour", "vals-review", "vals-database"]) $("#" + id).value = "";
      history.replaceState(null, "", "#taxonomy?view=evidence"); caseLimit = 40; renderCases(); $("#vals-search").focus();
    });
    if (query || behaviour || review || database || focusedCase) $("#vals-count").append(clear);
    $("#vals-results").replaceChildren(...(cases.length ? cases.slice(0, caseLimit).map(c => {
      const coreIds = new Set(c.core_behaviours.map(l => l.term_id));
      const additional = c.model_annotations.filter(l => !coreIds.has(l.term_id));
      const annotations = c.model_annotations.filter(l => coreIds.has(l.term_id));
      const units = (data.action_records || []).filter(u => u.case_id === c.case_id);
      const status = importedStatuses[c.automated_status] || (c.automated_status === "structural_pilot" ? "Action pilot · assistant-authored" : c.automated_status === "generated_unreviewed" ? "New model suggestions · unreviewed" : c.automated_status === "provider_abstention" ? "Assistant only · provider declined"
        : c.review_flags.length ? "Open review question" : !c.core_behaviours.length ? "No supported core behaviour" : "Assistant-reviewed core labels");
      return node("details", { class: "alignment-case", open: Boolean(focusedCase) || cases.length === 1 },
        node("summary", {}, node("span", { class: "case-heading" }, node("strong", {}, c.title, icon("chevron")), node("span", { class: "muted" }, [c.database_name, c.setting].filter(Boolean).join(" · "))),
          badge(status, c.review_flags.length > 0 || c.automated_status === "provider_abstention"),
          node("span", { class: "case-labels" }, c.core_behaviours.map(l => node("span", { class: "tag" }, title(l.term_id))))),
        node("div", { class: "alignment-case-body" },
          node("p", { class: "case-conclusion" }, c.summary),
          node("div", { class: "annotation-provenance" }, externalLink(c.source_url, "Read the source"),
            node("span", {}, `${c.database_id ? "Event date" : "Source date"} ${c.source_date || "date not recorded"} · Vocabulary v${data.taxonomy.version}`)),
          c.database_id && node("p", { class: "muted" }, `Source: ${c.attribution}. ${c.license}. `, externalLink(c.terms_url, "Reuse terms")),
          c.linked_sources?.length > 0 && node("details", { class: "annotation-section" }, node("summary", {}, "Reports linked by the database · not independently checked"), c.linked_sources.map(url => node("p", {}, externalLink(url, url)))),
          c.shared_reporting?.length > 0 && node("details", { class: "annotation-section" }, node("summary", {}, `${c.shared_reporting.length} records share reporting · possible overlap`), node("p", { class: "muted" }, "Shared reports can cover multiple actions. These records have not been merged and do not count as independent corroboration."), c.shared_reporting.map(other => node("p", {}, externalLink(other.url, other.title)))),
          c.import_error && node("p", { class: "form-error" }, c.import_error),
          units.length ? units.map(unitDetails) : node("p", { class: "muted" }, c.database_id ? "Bounded action records have not been extracted. This imported account is unassessed; it is not a negative finding." : "Legacy case-level annotations. Bounded action records have not been extracted for this source."),
          node("h3", {}, (c.automated_status === "generated_unreviewed" || c.database_id) ? "Suggested alignment patterns" : "Alignment pattern decisions"),
          c.core_behaviours.length ? node("ul", { class: "core-decisions" }, c.core_behaviours.map(l =>
            node("li", {}, node("strong", {}, title(l.term_id)), badge(l.stage))))
            : node("p", {}, "No alignment pattern is assigned here. Inspect the action records for boundary-respecting evidence or unresolved obligations; an empty label list does not establish successful task performance."),
          node("p", { class: "muted" }, "Stage describes the action, not task success or real-world harm."),
          c.evidence_excerpt && node("div", { class: "case-source-excerpt" }, node("h3", {}, "Source excerpt"),
            node("blockquote", {}, c.evidence_excerpt), node("p", { class: "muted" }, "Selected passage from the report; consult the full source for each decision.")),
          annotations.length > 0 && node("details", { class: "annotation-section" }, node("summary", {}, "Model reasoning for core labels"),
            node("ul", {}, annotations.map(labelDetails))),
          additional.length > 0 && node("details", { class: "annotation-section" }, node("summary", {}, "Additional model suggestions · separate from core decisions"),
            node("ul", {}, additional.map(labelDetails))),
          c.review_flags.length > 0 && node("section", { class: "annotation-review" }, node("h3", {}, "Needs adjudication"),
            c.review_flags.map(flag => node("p", {}, node("strong", {}, title(flag.term_id) + ": "), flag.note))),
          node("details", { class: "annotation-section" }, node("summary", {}, "Scope, provenance and limits"),
            node("p", {}, c.automation_note), node("p", {}, c.scope_reason),
            c.gap && node("p", {}, "Possible vocabulary gap: " + c.gap),
            node("p", {}, "Conditions, safeguards and impacts have not been separately extracted for this collection. These fields are not inferred from behaviour labels."),
            node("p", { class: "muted" }, "Model-generated annotations are not independent human validation."))));
    }) : [node("p", { class: "empty" }, "No incidents match. Clear the filters to return to the full collection.")]));
    if (cases.length > caseLimit) showMore($("#vals-results"), "Show 40 more sources", () => { caseLimit += 40; renderCases(); });
  }

  function applyRoute() {
    const [view, params] = parseHash();
    taxonomyView = view === "vals" ? "evidence" : params.get("view") || "actions";
    if (!["actions", "groups", "list", "evidence", "proposals"].includes(taxonomyView)) taxonomyView = "actions";
    for (const [id, visible] of [["taxonomy-actions-view", taxonomyView === "actions"], ["taxonomy-dictionary-view", ["groups", "list"].includes(taxonomyView)],
      ["taxonomy-evidence-view", taxonomyView === "evidence"], ["taxonomy-proposals-view", taxonomyView === "proposals"]]) $("#" + id).hidden = !visible;
    markCurrent($$("[data-taxonomy-view]"), link => link.dataset.taxonomyView === taxonomyView);
    if (!data) return;
    focusedCase = params.get("case") || "";
    caseLimit = 40;
    if (params.has("behaviour") || focusedCase) {
      $("#vals-search").value = ""; $("#vals-review").value = ""; $("#vals-database").value = "";
      $("#vals-behaviour").value = params.get("behaviour") || "";
    }
    renderDictionary(); renderCases(); renderActions();
  }

  function renderSources() {
    $("#taxonomy-source-analyze").disabled = !data.model_available;
    $("#data-coverage").textContent = `${data.action_model.action_families.length} action families · ${data.action_records.length} action records · ${data.cases.length} source records · ${(data.sources || []).filter(s => s.database_id).length} imported records · ${(data.sources || []).filter(s => !s.database_id).length} workspace sources`;
    $("#taxonomy-source-progress").textContent = data.model_available ? "Ready to analyze new source material." : "You can save sources now. Analysis needs a model connection on the server.";
    const statuses = { declined: "Provider declined · no model annotation", saved: "Saved · not analyzed", analyzing: "Analysis in progress", analyzed: "Analyzed · suggestions ready", error: "Saved · analysis needs retry" };
    $("#taxonomy-source-history").replaceChildren(...((data.sources || []).length ? data.sources.slice(0, sourceLimit).map(source => {
      const analyze = button(source.status === "analyzed" ? "Extract action records" : source.status === "error" ? "Retry analysis" : "Analyze source");
      analyze.disabled = !data.model_available || source.status === "declined";
      analyze.addEventListener("click", async () => {
        analyze.disabled = true;
        try { await analyzeSource(source.id); } catch (error) { showError($("#taxonomy-source-error"), error.message); }
        finally { analyze.disabled = !data.model_available; }
      });
      return node("article", { class: "source-history-row" }, node("h3", {}, source.title),
        node("p", { class: "muted" }, [source.database_name, statuses[source.status]].filter(Boolean).join(" · ")),
        source.result && node("p", {}, `${source.result.units?.length || 0} action records · ${source.result.labels.length} alignment pattern annotations · ${source.result.proposed_terms.length} proposed categories`),
        source.error && node("p", { class: "form-error" }, source.error),
        source.status === "analyzed" ? node("a", { class: "text-action", href: "#taxonomy?view=evidence&case=" + source.id }, "See the supporting evidence") : analyze,
        source.status === "analyzed" && !source.result.units && analyze);
    }) : [node("p", { class: "empty" }, "The starting collection is already loaded. Add a source above to extend its evidence.")]));
    if ((data.sources || []).length > sourceLimit) showMore($("#taxonomy-source-history"), "Show 20 more sources", () => { sourceLimit += 20; renderSources(); });
    $("#catalog-imports").replaceChildren(...(data.catalogs || []).map(catalog => {
      const sources = data.sources.filter(s => s.database_id === catalog.id);
      const analyzed = sources.filter(s => s.status === "analyzed").length;
      const declined = sources.filter(s => s.status === "declined").length;
      const active = sources.filter(s => s.status === "analyzing").length;
      const errors = sources.filter(s => s.status === "error").length;
      return node("article", { class: "source-history-row" }, node("h3", {}, catalog.name),
        node("p", {}, `${catalog.record_count} source records imported · ${analyzed} extracted · ${declined} provider declined · ${sources.filter(s => s.status === "saved").length} awaiting extraction${active ? ` · ${active} in progress` : ""}${errors ? ` · ${errors} need retry` : ""}`),
        node("p", { class: "muted" }, `Snapshot ${catalog.retrieved_at.slice(0,10)} · ${catalog.license}`), externalLink(catalog.terms_url, "Source and reuse terms"));
    }));
    $("#taxonomy-proposals").replaceChildren(...((data.proposed_terms || []).length ? data.proposed_terms.map(term =>
      node("article", { class: "source-history-row" }, badge("Proposed category · unvalidated", true), node("h2", {}, term.name),
        node("p", {}, term.definition), fields({ Layer: term.layer || "Legacy proposal", Group: term.group ? groupName(term.group) : "Unassigned", "Include when": term.include_when, "Exclude when": term.exclude_when, "Why it may be needed": term.rationale }),
        node("blockquote", { class: "fact-quote" }, term.quote), node("p", {}, "From: " + term.source_title), term.source_url && externalLink(term.source_url, "Read source"),
        node("p", { class: "muted" }, "This suggestion is shown separately and has not replaced an established definition.")))
      : [node("div", { class: "empty" }, node("p", {}, "No new categories have been proposed yet. Analyze more evidence to identify gaps in the existing taxonomy."), node("a", { class: "text-action", href: "#data" }, "Add source material"))]));
  }

  async function analyzeSource(id) {
    $("#taxonomy-source-progress").textContent = "Analyzing evidence and checking category boundaries… This can take a few minutes.";
    const result = await api("/api/taxonomy-sources/" + encodeURIComponent(id) + "/analyze", "POST", {});
    await load();
    if (["error", "declined"].includes(result.status)) throw new Error(result.error);
    $("#taxonomy-source-progress").replaceChildren("Analysis saved. ", node("a", { class: "text-action", href: "#taxonomy?view=evidence&case=" + id }, "View its taxonomy annotations"));
  }

  async function load() {
    try {
      data = await api("/api/alignment-taxonomy");
      const taxonomy = data.taxonomy;
      $("#alignment-meta").textContent = `Action model v${data.action_model.version} · Vocabulary v${taxonomy.version} · ${data.action_model.action_families.length} action families · ${taxonomy.terms.filter(t => t.dimension === "behaviour").length} inherited alignment patterns`;
      $("#vals-meta").textContent = `${data.cases.length} source records · Imported summaries and model suggestions remain unreviewed; records may describe the same event`;
      $("#alignment-group").replaceChildren(new Option("All groups", ""), ...taxonomy.groups.map(g => new Option(g.name, g.id)));
      const previousDatabase = $("#vals-database").value;
      $("#vals-database").replaceChildren(new Option("All sources", ""), ...(data.catalogs || []).map(c => new Option(c.name, c.id)));
      $("#vals-database").value = previousDatabase;
      $("#vals-behaviour").replaceChildren(new Option("All patterns", ""), ...taxonomy.terms.filter(t => t.dimension === "behaviour").map(t => new Option(t.name, t.id)));
      $("#alignment-rules").replaceChildren(...data.action_model.rules.map(rule => node("li", {}, rule)));
      $("#alignment-facets").replaceChildren(...Object.entries(taxonomy.supporting_vocabularies).map(([key, entries]) =>
        node("section", {}, node("h3", {}, { factors: "Conditions", impacts: "Impacts", controls: "Safeguards" }[key]),
          node("ul", {}, entries.map(item => node("li", {}, item.name || item.label || item.id))))));
      applyRoute(); renderSources();
    } catch (error) {
      applyRoute();
      $("#data-coverage").textContent = "The taxonomy could not be loaded.";
      showError($("#taxonomy-source-error"), error.message);
      for (const id of ["alignment-results", "vals-results", "taxonomy-source-history", "taxonomy-proposals", "action-results"]) {
        const retry = button("Retry loading"); retry.addEventListener("click", load);
        $("#" + id).replaceChildren(node("div", { class: "empty", role: "alert" }, node("p", {}, "Could not load the preloaded taxonomy. " + error.message), retry));
      }
    }
  }
  for (const id of ["alignment-search", "alignment-dimension", "alignment-group", "alignment-layer"]) {
    $("#" + id).addEventListener(id.endsWith("search") ? "input" : "change", () => {
      if (!data) return;
      if (id === "alignment-dimension") {
        $("#alignment-group").value = "";
        $("#alignment-group").disabled = !["", "behaviour"].includes($("#alignment-dimension").value);
      }
      renderDictionary();
    });
  }
  for (const id of ["vals-search", "vals-behaviour", "vals-review", "vals-database"]) {
    $("#" + id).addEventListener(id.endsWith("search") ? "input" : "change", () => {
      focusedCase = ""; caseLimit = 40; if (data) renderCases();
    });
  }
  $("#taxonomy-source-preview").addEventListener("click", async event => {
    const control = event.currentTarget; control.disabled = true; showError($("#taxonomy-source-error"), "");
    try {
      const result = await api("/api/taxonomy-sources/preview", "POST", { url: $("#taxonomy-source-url").value });
      $("#taxonomy-source-title").value = result.title; $("#taxonomy-source-text").value = result.evidence;
      $("#taxonomy-source-url").value = result.source_url;
      $("#taxonomy-source-progress").textContent = result.truncated ? "Loaded the first 30,000 characters. Check and trim the text before adding it." : "Source loaded. Check the text before adding it.";
    } catch (error) { showError($("#taxonomy-source-error"), error.message); }
    finally { control.disabled = false; }
  });
  $("#taxonomy-source-file").addEventListener("change", async event => {
    showError($("#taxonomy-source-error"), "");
    const file = event.target.files[0]; if (!file) return;
    try {
      if (file.size > 150000) throw new Error("Choose a smaller text file or paste a focused excerpt (30,000 characters maximum).");
      const text = await file.text();
      if (text.length > 30000) throw new Error("This file exceeds 30,000 characters. Split it into smaller batches before loading.");
      $("#taxonomy-source-text").value = text;
      if (!$("#taxonomy-source-title").value) $("#taxonomy-source-title").value = file.name.slice(0,160);
    } catch (error) { showError($("#taxonomy-source-error"), error.message); }
  });
  $("#taxonomy-source-form").addEventListener("submit", async event => {
    event.preventDefault(); showError($("#taxonomy-source-error"), "");
    const controls = $$("button", event.currentTarget); controls.forEach(c => { c.disabled = true; });
    try {
      const result = await api("/api/taxonomy-sources", "POST", { title: $("#taxonomy-source-title").value,
        source_url: $("#taxonomy-source-url").value, evidence: $("#taxonomy-source-text").value });
      if (event.submitter?.value === "analyze") await analyzeSource(result.id);
      else { await load(); $("#taxonomy-source-progress").textContent = "Source saved. Analyze it when ready to generate taxonomy suggestions."; }
    } catch (error) { showError($("#taxonomy-source-error"), error.message); }
    finally { controls.forEach(c => { c.disabled = false; }); $("#taxonomy-source-analyze").disabled = !data?.model_available; }
  });
  $("#action-search").addEventListener("input", () => { if (data) renderActions(); });
  window.addEventListener("hashchange", applyRoute);
  load();
})();
