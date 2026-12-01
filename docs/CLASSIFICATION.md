# Classification and judge

Agent classification assigns workbook taxonomy labels to a workbench incident, and a separate judge critiques the result. This is part of the [legacy workbench](WORKBENCH.md); the buttons below are in its evidence ledger and incident view, which cannot currently be opened in the browser. The API works. See [Processing incidents](PROCESSING.md#classify-incidents) for how to run it today.

Incident labels describe behaviour only. Explanatory types — T005 Emergent misalignment and T009 Alignment faking (`store.EXPLANATION_TYPE_IDS`) — stay in the taxonomy as research context, but they are removed from rule suggestions, hidden from the classifier and judge, and rejected when a reviewer assigns them.

## Requirements

Auto-classify requires an OpenRouter key (see [Processing incidents](PROCESSING.md#1-give-the-server-an-api-key)). Without a key, the button is disabled and explains the setup needed; initial rule-based labels still work.

## Classifier

**Auto-classify** in the evidence ledger runs a classifier agent on pending incidents matching the current filters, one incident at a time. Each incident also has its own Auto-classify button.

The agent uses the incident's pinned taxonomy and saved source evidence, with up to three model rounds and read-only tools for inspecting complete sources and taxonomy definitions. Each assigned type or circumstance must include a valid ID and an exact supporting source quote.

Initial intake labels still come from rules or curated Vals labels; the button performs agent analysis.

## Judge

A separate judge model call examines the classification against the same evidence and taxonomy. It records a verdict, evidence-linked findings, and classifier-prompt recommendations under **Agent assessment**.

The judge is a fallible critique, not an approval gate. Recommendations are stored for later improvements; they do not automatically rewrite prompts or train a model. Classifier and judge use the configured OpenRouter model in separate requests with separate instructions.

## Failures and protection

Reward-related results also run the [reward-hacking extraction](REWARD_HACKING.md). Classification and any successful enrichment are saved even if the judge or reward extraction fails, with errors retained for retry. A failed classifier or a concurrent edit leaves existing labels intact.

Reviewed incidents and manual corrections are protected from automatic reclassification. The classification source is tracked as rules, curated, agent, human, or legacy.

## History and privacy

Classification history (added by `store.init()`, see [Upgrading an existing deployment](DEPLOYMENT.md#upgrading-an-existing-deployment)) retains the input source snapshot, taxonomy version, classification, judge findings, errors, and generation metadata. This data can include private incident evidence.

Provider requests contain saved evidence and context, not review notes or prior curated label answers. [Recording and replay](MODEL_REQUESTS.md) applies to these requests.

## API

- `POST /api/incidents/<id>/classify` takes the current `revision`.
- `POST /api/incidents/classify` takes a single-element `incident_ids` array and returns the outcome. The UI sequences these requests for the filtered group.
- `POST /api/incidents/<id>/judge` takes the current `revision` and reruns just the judge against the latest non-stale classification.

Incident detail includes `classification_analysis` and `classification_locked`.

Calls are synchronous and can take several minutes for classification, reward extraction, and judging; the run command uses a 300-second worker timeout. No scheduler or automatic prompt-promotion loop is installed.
