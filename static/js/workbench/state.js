"use strict";
/* Legacy workbench: constants, mutable state and workspace loading. Its views are kept but not linked from navigation. */

const statusNames = { pending: "Needs review", accepted: "Accepted", excluded: "Excluded", workbook: "Workbook finding" };
const providerSetupHint = "OpenRouter is not connected. Set OPENROUTER_API_KEY in the server environment, then restart the server.";
// Workbook catalog columns per taxonomy tab: [ID, name, secondary detail].
const taxonomyColumns = {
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
// Misalignment types whose incidents get the reward hacking fields.
const rewardTypeIds = ["T001", "T002"];
const coreFactNames = { setting: "setting", task: "task", observed_behavior: "actions", conditions: "conditions",
  outcome: "outcome" };

const pageSize = 25;
const selected = new Set();
const dialog = $("#detail");

function splitIds(value) {
  return (value || "").split(";").map(id => id.trim()).filter(Boolean);
}

function typeNameMap() {
  return new Map(workspace.catalog.types.map(row => [row["Type ID"], row["Name"]]));
}

function canDraft(row) {
  return ["workbook", "accepted"].includes(row.status) && row.type_ids.length > 0;
}

async function loadWorkspace() {
  workspace = await api("/api/workspace");
  evidence = [...workspace.incidents, ...workspace.catalog.evidence.map(workbookEvidenceRow)];
  dropIneligibleSelections();
  renderWorkspaceStatus();
  renderCatalogFilters();
  renderIndustryFilters();
  renderTaskMiningAvailability();
  showError($("#workspace-error"), "");
  render();
}

function workbookEvidenceRow(row) {
  return {
    id: row["Evidence ID"], title: row["Observed behavior"], excerpt: row["Source-specific setting"],
    type_ids: splitIds(row["Type IDs"]),
    circumstance_ids: splitIds(row["Circumstance IDs"]), status: "workbook", record: row,
  };
}

function dropIneligibleSelections() {
  for (const id of selected) {
    if (!evidence.some(row => row.id === id && canDraft(row))) selected.delete(id);
  }
}
