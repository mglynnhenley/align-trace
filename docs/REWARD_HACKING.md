# Reward-hacking incident details

Workbench incidents labeled `T001` or `T002` carry a structured reward-hacking breakdown. This is part of the [legacy workbench](WORKBENCH.md).

## Fields

Incidents labeled `T001` or `T002` show **Reward hacking details**: intended objective, reward or success signal, observed optimization target, undesirable behavior, enabling conditions, and outcome.

These optional fields are stored inside the existing incident facts; no schema migration is needed. Saved details remain available after labels change. Blank fields mean the evidence does not establish the detail, and the optimization target is an interpretation of observed behavior rather than a claim about internal intent.

## Automatic analysis on intake

With the model provider configured, newly saved reward-labeled incidents automatically receive an evidence-grounded breakdown after intake commits. This applies to pasted evidence, passage imports, Vals imports, and feed discovery.

Provider errors retain the incident and its labels and are shown with retry guidance. Repeated imports do not rerun generation.

## Manual analysis

**Analyze reward hacking** remains available to retry or refresh the breakdown; save any pending edits first. Analysis saves details directly without accepting the incident or requiring approval.

Analysis sends the saved evidence, context, and public coverage excerpts to the provider, including private content if present in those fields; it excludes review notes, previous fact interpretations, and curated Vals labels/patterns. Recording mode captures these requests as well (see [Model requests](MODEL_REQUESTS.md)). The task-mining privacy boundary is unchanged.

## Evidence checks

The analysis checks each nonempty field against an exact source quote. This verifies quote presence, not that the quote logically supports the interpretation. Unsupported details stay blank; if no reward-hacking evidence is identified, existing details are retained.

A successful analysis replaces the previous breakdown. Concurrent edits reject stale analysis results.

## API

API clients can partially update `facts.reward_hacking` through the existing incident PATCH endpoint (`PATCH /api/incidents/<id>`). Supported string keys are `intended_objective`, `reward_signal`, `observed_optimization_target`, `undesirable_behavior`, `enabling_conditions`, and `outcome` (up to 1,600 characters each). Omitted keys are preserved; an empty string clears a field.

`POST /api/incidents/<id>/analyze-reward-hacking` takes `{"revision": <current revision>}` and returns the incident record, applicability, supporting quotes, and generation metadata. Quotes and metadata are returned with the analysis response; recording mode retains the full request and response for replay.
