"use strict";
/* Shows the live page for the current hash. Legacy workbench hashes fall back to "Add data". */

const pageNames = { data: "Add data", intake: "Evidence intake", ledger: "Evidence ledger", taxonomy: "Behaviour taxonomy", conditions: "Conditions",
  ideas: "Industry ideas", ideator: "Task mining", evals: "Saved ideas & drafts", faq: "FAQ" };

function navigate() {
  const [key] = parseHash();
  if (key === "main") return;
  const view = key === "taxonomy" || key === "vals" ? "taxonomy" : "data";
  for (const section of $$("[data-view]")) section.hidden = section.dataset.view !== view;
  markCurrent($$("[data-nav]"), link => link.dataset.nav === view);
  if ($("#crumb").textContent !== pageNames[view]) window.scrollTo(0, 0);
  $("#crumb").textContent = pageNames[view];
  document.title = pageNames[view] + " · AlignTrace";
}

window.addEventListener("hashchange", navigate);
navigate();
