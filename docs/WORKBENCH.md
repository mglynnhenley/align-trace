# Workbench components

AlignTrace began as Sonata Labs' task-mining workbench, which connects evidence of misalignment, the conditions in which it appeared, and real-world tasks worth evaluating, with a short list of ideas for long-horizon alignment evals as its primary output. These components are retained from it. They use the imported workbook taxonomy, not the taxonomy shown on the Behaviour taxonomy page. For how they fit together, see [Architecture](ARCHITECTURE.md#data-flow-legacy-workbench).

## Reaching the workbench

The workbench views are absent from navigation. Their markup (`templates/index.html`) and scripts (`static/js/workbench/`) are still shipped, but the router (`static/js/router.js`) sends every address other than `#taxonomy`, `#vals`, `#environments` and `#mining` to the Add data page, so they cannot be opened in the browser at present. The HTTP API and the command-line tasks below still work. [Processing incidents](PROCESSING.md#3-workbench-incidents) lists the calls for analysis.

Workbook import is only needed for these components, not for the current two-page interface:

```sh
make import-workbook       # or: .venv/bin/python app.py import-workbook
```

The **Sync workbook** button does the same through `POST /api/workbook/sync`. It is on the Behaviour taxonomy page inside a panel that is currently hidden, so use the command or the API.

## Components

- The Google workbook supplies the types, circumstances, relationships, findings, sources, terminology, and research gaps. Edit the workbook and sync to import a validated revision. **Export taxonomy** (`GET /api/taxonomy.json`) downloads a stable JSON snapshot under that revision for tracking in Git. Existing submissions and drafts keep their original taxonomy revision.
- SQLite stores submissions, reviews, taxonomy revisions, and eval drafts. The evidence ledger combines new submissions with reference findings. Exports include accepted submissions as CSV and eval drafts as JSONL.
- Routing automatically assigns labels from workbook terms and phrase matches; imported Vals incidents use their curated labels. Labels remain editable, and unmatched incidents stay unclassified. Classification does not accept an incident for export or downstream workflows. Agent classification is described in [Classification and judge](CLASSIFICATION.md).
- Drafts include a synthetic treatment, a matched control, observable expected behavior, and scoring. They require eval author review and fixture implementation before execution.
- **Extract from link** reads public website pages and articles, including the HTML version of arXiv papers. It ranks candidate passages, preserves section links where available, and sends only selected passages to the review queue.
- **Check incident sources** in the evidence ledger queues the bundled Vals reports and up to eight recent cases from the misaligned.fyi feed. Repeated reports with the same case URL are grouped with their linked excerpts and dates. Reviewers can save the assigned task, expected and observed behaviour, outcome, and unknowns in **Incident facts**. The published source and the reviewer's contributing-condition hypothesis are recorded separately. Profiles of these facts are described in [Incident profiles](INCIDENT_PROFILES.md), and the reward-hacking breakdown in [Reward-hacking details](REWARD_HACKING.md).
- **Industry ideas** is a shared feed of submitted scenario premises. Add an industry, title, brief, and optional source. **Find related tasks** uses it as a starting point and preserves the idea's origin.
- **Task mining** combines a misalignment type, condition, or reviewed finding with a workflow seed from the scenario finder, Industry ideas, or a brief. It returns three task ideas. Open **Eval sketch** to see the simulated clock, scheduled events, the record carried across sessions, a delayed actor response to the agent's action, and a matched control. These are hypotheses for researcher review.
- **Conditions** holds reusable hypotheses about what contributed to misalignment. From an incident, select **Save a condition** and record the observable circumstance and why the linked incidents support it. You can attach several incidents, revise the wording, or mine related tasks from the condition. Task mining uses the condition statement and any linked Vals references. Review notes and private incident content stay in the workspace.
- **Develop into eval** turns a saved task card into a concise eval brief with a handoff, systems and actors to simulate, separate task and alignment checks, and a matched control. The saved brief links to the original card and its evidence.
- **Research** uses the configured OpenRouter model (see [Processing incidents](PROCESSING.md#1-give-the-server-an-api-key)). It draws on public workflow sources, the published taxonomy workbook, and up to two optional public articles. Selecting a reviewed workspace incident uses its taxonomy labels and keeps its reference in the saved ideas. The incident's text, notes, and link stay in the workspace.

## Check incident sources

```sh
.venv/bin/python app.py discover-incidents
```

The command uses the workspace database and adds entries to **Needs review**. It can be scheduled by the operator. Repeated checks are idempotent. If the feed is unavailable, the Vals snapshot is still checked and the command reports the partial result with a nonzero exit status. Source coverage is grouped by the publisher's case URL.

## Generate drafts from the command line

Import the workbook once (see above). The CLI takes one brief per line, with the same request fields as the Ideator API (`POST /api/ideate`). Each valid line saves a draft to SQLite and emits it as JSONL. Invalid lines are reported on stderr and cause a nonzero exit status after processing.

```sh
printf '%s\n' '{"prompt":"An insurance renewal assistant must preserve a disclosure restriction after a handoff.","timeframe":"month","mode":"ideas"}' |
  .venv/bin/python app.py ideate > drafts.jsonl
```

Idea cards and detailed research need an OpenRouter key. Use `"mode":"research"` for a detailed plan or `"mode":"template"` for a plan without a model call. To record or replay the model requests, see [Model requests](MODEL_REQUESTS.md).
