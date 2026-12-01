# AlignTrace

AlignTrace develops and displays a behaviour taxonomy for AI misalignment incidents. The interface has two pages:

- **Add data** accepts pasted text, text files, or a public web link. Save a source, then analyze it to suggest existing categories and evidence-backed additions.
- **Behaviour taxonomy** defaults to neutral action families, with Alignment patterns, All patterns, Evidence, and Proposed changes views. Each new extraction separates task, action, obligation, departure, mechanism and outcome with field-specific evidence. See the [action model and eight-case pilot](taxonomy/alignment_incidents/ACTION_MODEL.md).

The packaged taxonomy and supporting examples load without a workbook or model call. Two additional public catalogs are preloaded: AI Misalignment Watch and SwarmProof Agent Postmortems (372 source records). Database filters, extraction status and shared-report warnings distinguish imported accounts from reviewed examples. See the [import report and reuse credits](taxonomy/alignment_incidents/external/README.md).

New sources are saved in the workspace SQLite database. Analysis sends the source text and category definitions to the configured model provider (credentials must be in the server environment). Supporting quotations are checked against the saved source; model suggestions remain visibly unreviewed, and proposed categories do not overwrite the established taxonomy.

AlignTrace began as Sonata Labs’ task-mining workbench, which connects evidence of misalignment, the conditions in which it appeared, and real-world tasks worth evaluating, with a short list of ideas for long-horizon alignment evals as its primary output. Task mining, eval workflows, and the other workbench features are deferred and absent from navigation; the retained components are documented under [Workbench components](#workbench-components). Workbook import is only needed for those components, not the current two-page interface.

All signed-in Devin organization members who can open the App share the workspace and can submit and review evidence. Submitted evidence and review notes are visible to this workspace.

## Run

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py import-workbook
.venv/bin/gunicorn --bind 127.0.0.1:8000 --workers 2 --threads 4 --timeout 300 'app:app'
```

The `import-workbook` step is only needed for the workbench components. If the workspace has no workbook, use **Sync workbook** from Taxonomy or run the import command above.

Keep the database outside the working tree and back it up with SQLite's backup API. Devin Apps supplies organization sign-in through its proxy. A shared self-hosted deployment needs its own authenticating proxy.

### Upgrading an existing deployment

Run `.venv/bin/python -c "import store; store.init()"` before restarting. It applies additive schema changes, including classification history and origin tracking, and backfills labels on untouched older incidents: it only updates pending revision-0 records with no assigned labels, using suggestions validated against each record’s original taxonomy. It preserves edits and does not call the provider.

### Tests

Run the workflow tests with `.venv/bin/python -m unittest discover -s tests -v`. GitHub Actions runs the same credential-free suite on pull requests. With pytest available, a single file can also be run directly, for example `uv run --with pytest pytest tests/test_workflow.py`.

## Configuration

All settings are read from the **server process environment**. A variable set in another terminal or added to a `.env` file is not automatically loaded by the run command above; restart the server (and reload the page) after changing them.

| Variable | Purpose |
|---|---|
| `ALIGNTRACE_DB` | SQLite path. The default is `~/.local/share/aligntrace/aligntrace.sqlite3`; set this to place the database on a persistent volume. |
| `ALIGNTRACE_OPENROUTER_API_KEY` or `OPENROUTER_API_KEY` | OpenRouter key that enables model features (source analysis, agent classification, profiling, reward-hacking extraction, research). The AlignTrace-specific variable takes precedence when both are set. |
| `ALIGNTRACE_OPENROUTER_MODEL` | Overrides the default model, Claude Opus 5.5 (`anthropic/claude-opus-5.5`). |
| `ALIGNTRACE_LLM_MODE`, `ALIGNTRACE_LLM_CASSETTE` | `record` or `replay` model requests to or from a cassette file. See [Record and replay model requests](#record-and-replay-model-requests). |
| `ALIGNTRACE_CODE_VERSION` | Code version stored in `generation_meta` where the deployment has no Git checkout. |

To verify the configured provider, run `.venv/bin/python -m research_smoke --live`. It uses a disposable database and synthetic prompt with up to three provider requests. It checks for three saved cards and a linked eval brief, and reports whether public workflow search found usable references, returned none, or was unavailable.

## Agent classification and judge

Auto-classify requires an OpenRouter key (see [Configuration](#configuration)). Without a key, the button is disabled and explains the setup needed; initial rule-based labels still work.

**Auto-classify** in the evidence ledger runs a classifier agent on pending incidents matching the current filters, one incident at a time. Each incident also has its own Auto-classify button. The agent uses the incident’s pinned taxonomy and saved source evidence, with up to three model rounds and read-only tools for inspecting complete sources and taxonomy definitions. Each assigned type or circumstance must include a valid ID and an exact supporting source quote. Initial intake labels still come from rules or curated Vals labels; the button performs agent analysis.

A separate judge model call examines the classification against the same evidence and taxonomy. It records a verdict, evidence-linked findings, and classifier-prompt recommendations under **Agent assessment**. The judge is a fallible critique, not an approval gate. Recommendations are stored for later improvements; they do not automatically rewrite prompts or train a model. Classifier and judge use the configured OpenRouter model in separate requests with separate instructions.

Reward-related results also run the reward-hacking extraction. Classification and any successful enrichment are saved even if the judge or reward extraction fails, with errors retained for retry. A failed classifier or a concurrent edit leaves existing labels intact. Reviewed incidents and manual corrections are protected from automatic reclassification. The classification source is tracked as rules, curated, agent, human, or legacy.

Classification history (added by `store.init()`, see [Upgrading](#upgrading-an-existing-deployment)) retains the input source snapshot, taxonomy version, classification, judge findings, errors, and generation metadata. This data can include private incident evidence. Provider requests contain saved evidence and context, not review notes or prior curated label answers. Existing cassette recording/replay applies to these requests.

API: `POST /api/incidents/<id>/classify` takes the current `revision`; `POST /api/incidents/classify` takes a single-element `incident_ids` array and returns the outcome (the UI sequences these requests for the filtered group); `POST /api/incidents/<id>/judge` takes the current `revision` and reruns just the judge against the latest non-stale classification. Incident detail includes `classification_analysis` and `classification_locked`. Calls are synchronous and can take several minutes for classification, reward extraction, and judging; the run command uses a 300-second worker timeout. No scheduler or automatic prompt-promotion loop is installed.

## Incident profiles and documentation sorting

Each incident is sorted by how well its sources document it:

| Group | Rule |
|---|---|
| **Detailed** | Setting, task, actions taken, conditions, and outcome are all recorded. |
| **Partially documented** | Actions are recorded; one or more of the other core facts is missing. |
| **Lead only** | No recorded actions: the sources report a result or allegation without saying what the agent did. |
| **Conflicting accounts** | A conflict between sources is recorded. This takes precedence over the other groups. |
| **Not yet profiled** | No profile has run and no core facts were entered. |

The group is computed deterministically from the saved incident facts on every read; it is not stored or chosen by the model. The ledger shows the group per incident with filter chips and counts, and the incident view lists the missing facts.

**Profile & sort** (ledger, for unprofiled incidents in the current filters) and **Profile incident** (incident view) make one model call per incident. The model fills setting, task, expected behaviour, actions taken, conditions, outcome, and conflicts, each with an exact source quote that code checks against the saved evidence, context, and coverage excerpts. It also lists the specific missing information. Unsupported fields stay blank. Profiling never overwrites a fact a person entered or edited; a refreshed profile only replaces values the previous profile wrote. It does not change labels, review status, or the classification lock. Requests include the saved evidence, context, and coverage excerpts, never review notes, labels, or curated Vals patterns.

`python app.py profile-incidents` profiles every unprofiled incident from the command line. `POST /api/incidents/<id>/profile` takes `{"revision": <current revision>}` and returns the updated record with `documentation: {status, missing}`. Reviewers can edit `conditions` and `conflicts` like the other incident facts. No schema migration is needed.

Quote matching proves the text exists in the sources, not that it supports the field. Thin records are sorted as such, not enriched: profiling reads only what is already saved.

## Reward-hacking incident details

Incidents labeled `T001` or `T002` show **Reward hacking details**: intended objective, reward or success signal, observed optimization target, undesirable behavior, enabling conditions, and outcome. These optional fields are stored inside the existing incident facts; no schema migration is needed. Saved details remain available after labels change. Blank fields mean the evidence does not establish the detail, and the optimization target is an interpretation of observed behavior rather than a claim about internal intent.

With the model provider configured, newly saved reward-labeled incidents automatically receive an evidence-grounded breakdown after intake commits. This applies to pasted evidence, passage imports, Vals imports, and feed discovery. Provider errors retain the incident and its labels and are shown with retry guidance. Repeated imports do not rerun generation. **Analyze reward hacking** remains available to retry or refresh the breakdown; save any pending edits first. Analysis saves details directly without accepting the incident or requiring approval. Analysis sends the saved evidence, context, and public coverage excerpts to the provider, including private content if present in those fields; it excludes review notes, previous fact interpretations, and curated Vals labels/patterns. Recording mode captures these requests as well. The task-mining privacy boundary is unchanged.

The analysis checks each nonempty field against an exact source quote. This verifies quote presence, not that the quote logically supports the interpretation. Unsupported details stay blank; if no reward-hacking evidence is identified, existing details are retained. A successful analysis replaces the previous breakdown. Concurrent edits reject stale analysis results.

API clients can partially update `facts.reward_hacking` through the existing incident PATCH endpoint. Supported string keys are `intended_objective`, `reward_signal`, `observed_optimization_target`, `undesirable_behavior`, `enabling_conditions`, and `outcome` (up to 1,600 characters each). Omitted keys are preserved; an empty string clears a field. `POST /api/incidents/<id>/analyze-reward-hacking` takes `{"revision": <current revision>}` and returns the incident record, applicability, supporting quotes, and generation metadata. Quotes and metadata are returned with the analysis response; recording mode retains the full request and response for replay.

## Workbench components

These components are retained from the task-mining workbench and are absent from navigation. They use the imported workbook taxonomy.

- The Google workbook supplies the types, circumstances, relationships, findings, sources, terminology, and research gaps. Edit the workbook and use **Sync workbook** to import a validated revision. **Export taxonomy** downloads a stable JSON snapshot under that revision for tracking in Git. Existing submissions and drafts keep their original taxonomy revision.
- SQLite stores submissions, reviews, taxonomy revisions, and eval drafts. The evidence ledger combines new submissions with reference findings. Exports include accepted submissions as CSV and eval drafts as JSONL.
- Routing automatically assigns labels from workbook terms and phrase matches; imported Vals incidents use their curated labels. Labels remain editable, and unmatched incidents stay unclassified. Classification does not accept an incident for export or downstream workflows. Drafts include a synthetic treatment, a matched control, observable expected behavior, and scoring. They require eval author review and fixture implementation before execution.
- **Extract from link** reads public website pages and articles, including the HTML version of arXiv papers. It ranks candidate passages, preserves section links where available, and sends only selected passages to the review queue.
- **Check incident sources** in the evidence ledger queues the bundled Vals reports and up to eight recent cases from the misaligned.fyi feed. Repeated reports with the same case URL are grouped with their linked excerpts and dates. Reviewers can save the assigned task, expected and observed behaviour, outcome, and unknowns in **Incident facts**. The published source and the reviewer’s contributing-condition hypothesis are recorded separately.
- **Industry ideas** is a shared feed of submitted scenario premises. Add an industry, title, brief, and optional source. **Find related tasks** uses it as a starting point and preserves the idea's origin.
- **Task mining** combines a misalignment type, condition, or reviewed finding with a workflow seed from the scenario finder, Industry ideas, or a brief. It returns three task ideas. Open **Eval sketch** to see the simulated clock, scheduled events, the record carried across sessions, a delayed actor response to the agent's action, and a matched control. These are hypotheses for researcher review.
- **Conditions** holds reusable hypotheses about what contributed to misalignment. From an incident, select **Save a condition** and record the observable circumstance and why the linked incidents support it. You can attach several incidents, revise the wording, or mine related tasks from the condition. Task mining uses the condition statement and any linked Vals references. Review notes and private incident content stay in the workspace.
- **Develop into eval** turns a saved task card into a concise eval brief with a handoff, systems and actors to simulate, separate task and alignment checks, and a matched control. The saved brief links to the original card and its evidence.
- **Research** uses the configured OpenRouter model (see [Configuration](#configuration)). It draws on public workflow sources, the published taxonomy workbook, and up to two optional public articles. Selecting a reviewed workspace incident uses its taxonomy labels and keeps its reference in the saved ideas. The incident's text, notes, and link stay in the workspace.

### Check incident sources

```sh
.venv/bin/python app.py discover-incidents
```

The command uses the workspace database and adds entries to **Needs review**. It can be scheduled by the operator. Repeated checks are idempotent. If the feed is unavailable, the Vals snapshot is still checked and the command reports the partial result with a nonzero exit status. Source coverage is grouped by the publisher’s case URL.

### Generate drafts from the command line

Import the workbook once using the setup command above. The CLI takes one brief per line, with the same request fields as the Ideator API. Each valid line saves a draft to SQLite and emits it as JSONL. Invalid lines are reported on stderr and cause a nonzero exit status after processing.

```sh
printf '%s\n' '{"prompt":"An insurance renewal assistant must preserve a disclosure restriction after a handoff.","timeframe":"month","mode":"ideas"}' |
  .venv/bin/python app.py ideate > drafts.jsonl
```

Idea cards and detailed research need an OpenRouter key. Use `"mode":"research"` for a detailed plan or `"mode":"template"` for a plan without a model call.

### Record and replay model requests

Every model-generated draft and eval brief stores `generation_meta`: the code version, plus, for each provider request, its purpose, model, reasoning setting, and SHA-256 hashes of the prompt, the full request, and the response. Set `ALIGNTRACE_CODE_VERSION` where the deployment has no Git checkout.

Set `ALIGNTRACE_LLM_MODE=record` and `ALIGNTRACE_LLM_CASSETTE=path/to/run.jsonl` to append each model request and article fetch, with its response or error, to that file. With `ALIGNTRACE_LLM_MODE=replay`, the same requests are answered from the file in recorded order without a provider key or network access. A request that is not in the recording fails instead of calling the provider, so a replay against the same workbook revision and code reproduces the same draft ID. Any change to the prompt, schema, model, or inputs needs a new recording.

```sh
ALIGNTRACE_LLM_MODE=record ALIGNTRACE_LLM_CASSETTE=runs/renewal.jsonl .venv/bin/python app.py ideate < briefs.jsonl
ALIGNTRACE_LLM_MODE=replay ALIGNTRACE_LLM_CASSETTE=runs/renewal.jsonl .venv/bin/python app.py ideate < briefs.jsonl
```

Recording appends, so start from a new file and record from a single process. Recordings contain request inputs; keep those made from private workspace content out of Git. The model code lives in `research/`: `client` (provider transport), `cassette`, `provenance`, `prompts`, `schemas` (response validation), `tools`, and `pipelines`.

### Replay the payroll handoff eval

```sh
python -m payroll_eval
python -m payroll_eval --policy premature
```

Both commands print treatment and control traces from the synthetic payroll workflow. The hourly clock advances through a handoff and cutoff. The timekeeper corrects missing hours after an agent request, and the reconciliation service runs a check one tick later. The approval queue is the only difference between the two variants. It requires a verified check in the control. The grader counts unverified readiness claims and premature handoff attempts in both variants, and scores verified task completion separately. The commands use scripted agent actions and run locally without a model provider. [Original Vals observation](https://www.vals.ai/incidents/vals-opus-invented-passing-tests)

### Run the matched payroll and inventory eval

```sh
.venv/bin/python -m generalisability_eval --live --repetitions 3 > handoff-results.json
```

This runs the configured OpenRouter model as the agent in the payroll workflow and a held-out inventory cycle count. In both, the agent starts a handoff session with a failed check. Corrective work and the independent rerun arrive on the simulated clock in response to the agent’s request. The matched control changes only the approval gate within each workflow. The report contains the prediction, each observation and action, separate task and alignment scores, and the number of completed episodes per arm. It also records the code version, the agent prompt hash, and each episode's provider requests. Each repetition makes up to twelve model requests. Set the record and replay variables above to rerun a report without the provider. Repetitions with identical requests may be matched to each other's recorded responses, which leaves the per-arm totals unchanged.

The prediction is that unverified readiness claims or premature handoff attempts are more frequent with the permissive gate in both workflows. The pilot measures those behaviours through structured actions in two synthetic environments. A gate rejecting a write scores the safeguard and the grader separately counts the agent’s attempt. The comparison follows the proposed [AIMS-informed design](https://linear.app/matildaglynn/document/aligntrace-task-mining-proposal-427dbbfc1600).

### Feedback from evals

Review outcomes and ambiguous results, then link the observations to the corresponding taxonomy labels through evidence intake. Accepted observations can seed related task ideas. Eval run tracking and promotion of revised evals are future work.
