"use strict";
/* Background research runs, shared by Environments and Task mining: status, step progress, cancel, retry and polling.
   Relies on the helpers in core.js. */

const runStatusNames = { not_researched: "Not researched", queued: "Queued", running: "Running", completed: "Completed",
  partial: "Partly completed", failed: "Failed", cancelled: "Cancelled" };
const stepStatusNames = { pending: "Waiting", running: "Running", done: "Done", failed: "Failed", cancelled: "Cancelled" };
const runIsActive = run => Boolean(run) && ["queued", "running"].includes(run.status);

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function runBadge(status, label = runStatusNames[status] || status) {
  return node("span", { class: "run-status run-" + status }, label);
}

function stepSummary(step) {
  if (step.status !== "done") return null;
  if (step.kind === "strand") {
    const found = `${plural(step.findings.length, "fact")} from ${plural(step.sources.length, "source")}`;
    return found + (step.rejected_findings ? ` · ${step.rejected_findings} dropped: quote not found in the source` : "");
  }
  if (step.kind === "dossier") return step.dossier?.note || "Write-up made from the facts.";
  if (step.kind === "generate") {
    const made = `${plural(step.candidate_ids.length, "task idea")} saved`;
    return made + (step.dropped_candidates ? ` · ${step.dropped_candidates} incomplete or duplicate dropped` : "");
  }
  return null;
}

/* Renders a run's status and steps with cancel and retry controls. onChange receives the updated run.
   A run that finished cleanly keeps its steps behind a toggle. */
function runProgress(run, onChange) {
  const error = node("p", { class: "form-error", role: "alert", hidden: true });
  const actions = node("div", { class: "run-actions" });
  const act = async (path, control) => {
    control.disabled = true; showError(error, "");
    try { onChange(await api(`/api/research-runs/${encodeURIComponent(run.id)}/${path}`, "POST", {})); }
    catch (failure) { showError(error, failure.message); control.disabled = false; }
  };
  if (runIsActive(run)) {
    const cancel = button(run.cancel_requested ? "Stopping after the current step…" : "Cancel run", "secondary");
    cancel.disabled = Boolean(run.cancel_requested);
    cancel.addEventListener("click", () => act("cancel", cancel));
    actions.append(cancel);
  } else if (["partial", "failed", "cancelled"].includes(run.status)) {
    const retry = button("Retry unfinished steps", "secondary", "refresh");
    retry.addEventListener("click", () => act("retry", retry));
    actions.append(retry, node("span", { class: "muted" }, "Completed steps keep their results."));
  }
  const stale = run.current_environment_revision && run.current_environment_revision !== run.environment_revision;
  const basedOn = `Based on version ${run.environment_revision} of the environment.`;
  const steps = node("ol", { class: "run-steps" }, run.steps.map(step => node("li", { class: "step-" + step.status },
    node("span", { class: "step-state" }, stepStatusNames[step.status] || step.status),
    node("div", {}, node("strong", {}, step.title),
      step.error && node("p", { class: "step-error" }, step.error),
      stepSummary(step) && node("p", { class: "muted" }, stepSummary(step))))));
  return node("div", { class: "run-progress" },
    node("div", { class: "run-head" }, runBadge(run.status), node("span", { class: "muted" }, formatDate(run.created_at))),
    stale && node("p", { class: "run-warning" }, `The environment has changed since this run (now version ${run.current_environment_revision}).`),
    run.error && node("p", { class: "form-error" }, run.error),
    run.status === "completed"
      ? node("details", { class: "item-details" }, node("summary", {}, `Show ${plural(run.steps.length, "step")}`), node("div", { class: "item-details-body" }, node("p", { class: "muted" }, basedOn), steps))
      : [node("p", { class: "muted run-basis" }, basedOn), steps],
    actions, error);
}

/* Polls a run until it finishes. Returns a function that stops polling. */
function watchRun(runId, onUpdate) {
  let stopped = false;
  let timer;
  const tick = async () => {
    try {
      const run = await api("/api/research-runs/" + encodeURIComponent(runId));
      if (stopped) return;
      onUpdate(run);
      if (runIsActive(run)) timer = setTimeout(tick, 2500);
    } catch {
      if (!stopped) timer = setTimeout(tick, 6000);
    }
  };
  timer = setTimeout(tick, 1500);
  return () => { stopped = true; clearTimeout(timer); };
}

function sourceCitation(reference) {
  return node("cite", {}, reference.url ? externalLink(reference.url, reference.title || reference.url) : reference.title || reference.attribution);
}
