# Architecture

AlignTrace is a Flask app backed by one SQLite database, with a vanilla JavaScript front end. This page maps the modules and traces how data moves through them.

The work has four stages: **processing → analysis → review → task mining**. The code has two pipelines that cover those stages differently:

- **Taxonomy sources** is the current interface's **Add data** and **Behaviour taxonomy** pages. It covers processing, analysis and a read-only form of review.
- **Environments and task mining** are the current interface's other two pages. Task mining draws on the taxonomy's behaviour definitions and labelled action records. See [Environments and task mining](ENVIRONMENTS.md).
- **The legacy workbench** covers all four stages for incidents stored in SQLite. Its interface is retained in the code but cannot be opened in the browser (see [Workbench components](WORKBENCH.md)), so it is reached through the HTTP API and the command line.

## Module map

### Entry points and HTTP layer

| Module | Owns |
|---|---|
| `app.py` | The Flask app: registers the blueprints and the request guards (JSON-only, same-site writes, security headers, JSON errors). `gunicorn 'app:app'` serves it; `python app.py <command>` hands off to `cli.py`. |
| `cli.py` | The commands `import-workbook`, `ideate`, `discover-incidents` and `profile-incidents`. |
| `routes/__init__.py` | The list of blueprints `app.py` registers. |
| `routes/common.py` | Request parsing, database access and incident loading shared by the route modules. |
| `routes/workspace.py` | The page shell (`/`), the workbench snapshot (`/api/workspace`) and workbook sync. |
| `routes/taxonomy.py` | The taxonomy snapshot and taxonomy sources: save, preview a link, analyze. |
| `routes/incidents.py` | Workbench incident intake (manual, link passages, Vals reports, feed discovery), detail and human review. |
| `routes/incident_analysis.py` | Model-assisted incident analysis: reward hacking, classification, judge and profile. |
| `routes/conditions.py` | Conditions and industry ideas. |
| `routes/drafts.py` | Eval drafts from reviewed evidence, task-idea archiving, and the workbook finding behind a draft. |
| `routes/ideation.py` | Task ideation and follow-ups on saved cards (explore, develop into an eval brief). |
| `routes/environments.py` | Environments, background research runs, task mining and task candidates. |
| `routes/exports.py` | Downloads: drafts (JSONL), workbook taxonomy (JSON), accepted incidents (CSV). |

### Front end

| File | Owns |
|---|---|
| `templates/index.html` | The single page that holds every view. |
| `static/js/core.js` | Shared DOM, request and formatting helpers. |
| `static/js/router.js` | Shows the page for the current hash: `#taxonomy` (and `#vals`), `#environments` and `#mining`. Every other hash, including the workbench views, falls back to Add data. |
| `static/js/taxonomy.js` | The Add data and Behaviour taxonomy pages. |
| `static/js/runs.js`, `environments.js`, `mining.js` | Research run progress, the Environments page and the Task mining page. |
| `static/js/workbench/` | The legacy workbench: `state.js` (state and workspace loading), `views.js` (rendering), `dialogs.js` (detail dialogs), `events.js` (actions and event wiring). |
| `static/css/` | `base.css`, `taxonomy.css` and `workbench.css`. |

### Taxonomy sources pipeline

| Module | Owns |
|---|---|
| `alignment_taxonomy.py` | Read-only load of the pinned taxonomy, preloaded cases, action model and action pilot from `taxonomy/alignment_incidents/`. No provider or database calls. |
| `external_catalogs.py` | The bundled public catalogs (`taxonomy/alignment_incidents/external/imports.json`) and their pinned snapshot hashes. |
| `taxonomy_sources.py` | Saving sources, running analysis (`generate()`), and merging analyzed sources into the taxonomy snapshot the UI reads (`current_snapshot()`). |
| `environments.py` | Environments, research runs and their background execution, task candidates. See [Environments and task mining](ENVIRONMENTS.md). |
| `action_records.py` | The action-record extraction schema and its validation, including the exact-quote checks. |
| `taxonomy/alignment_incidents/` | Taxonomy data, documentation and the scripts that build it. See its [README](../taxonomy/alignment_incidents/README.md). |
| `experiments/vals-taxonomy/` | The completed experiment that tested and revised the taxonomy (v0.1 → v0.2 → v0.3) on 16 Vals AI reports. History only; the app does not load it. See its [report](../experiments/vals-taxonomy/REPORT.md). |

### Legacy workbench pipeline

| Module | Owns |
|---|---|
| `store.py` | The SQLite schema, connections, additive migrations, label backfill and immutable workbook revisions. |
| `workbook.py` | Fetching and parsing the public Google workbook export (the workbench taxonomy). |
| `routing.py` | Rule-based initial labels from workbook terms and phrase matches. |
| `vals_incidents.py` | Curated summaries and labels for the bundled Vals AI incident reports (`vals_incidents.json`). |
| `incident_discovery.py` | Reading recent cases from the misaligned.fyi feed. |
| `extract.py` | Fetching one public page safely and ranking candidate passages. Also used by **Read link** on the Add data page. |
| `evals.py` | Deterministic, model-neutral eval drafts for each labeled evidence and type pair. |
| `ideator.py` | The scenario library and model-free eval plans from a prompt and optional taxonomy type. |
| `payroll_eval.py` | The deterministic payroll handoff environment. See [Evals](EVALS.md). |
| `generalisability_eval.py` | The matched payroll and inventory eval run against the configured model. See [Evals](EVALS.md). |
| `research_smoke.py` | An opt-in live check of the model provider using a disposable database. |

### Model access (`research/`)

Every model call goes through this package. Both pipelines use it.

| Module | Owns |
|---|---|
| `client` | Provider transport. The only module that sends requests to OpenRouter; reads the API key and model. |
| `cassette` | Recording and replaying model requests and article fetches. See [Model requests](MODEL_REQUESTS.md). |
| `provenance` | The `generation_meta` record of model, prompt hashes and code version. |
| `errors` | `ResearchError`, the user-facing failure. |
| `prompts` | Instructions for task mining, eval briefs and detailed plans. |
| `schemas` | Response schemas and validation. |
| `tools` | Read-only tools the model can call: workbook evidence search and article reading. |
| `pipelines` | Task mining, eval briefs and detailed plans. |
| `incidents` | Incident evidence sources and reward-hacking breakdowns. |
| `profile` | Incident profiles and the deterministic documentation status. |
| `classification` | The classification agent. |
| `classification_judge` | The independent critique of a classification. |
| `environment_research` | Environment research strands, the environment account and task candidates. |

## Data flow: taxonomy sources

1. **Processing.** Source material comes from two places.
   - Bundled catalogs: 372 records from AI Misalignment Watch and SwarmProof Agent Postmortems, loaded from `imports.json` by `external_catalogs.bundle()`. They are built offline by the scripts in `taxonomy/alignment_incidents/external/` (see [its README](../taxonomy/alignment_incidents/external/README.md)).
   - User-added sources: pasted text, a text file, or a public page read by **Read link** (`POST /api/taxonomy-sources/preview`). **Save source** calls `POST /api/taxonomy-sources`, and `taxonomy_sources.save()` writes the source to the `taxonomy_sources` table with status `saved`. The table is created on first use.
2. **Analysis.** **Analyze source** (or **Add & analyze**) calls `POST /api/taxonomy-sources/<id>/analyze` (`routes/taxonomy.py`), which runs `taxonomy_sources.generate()`:
   - A bundled source is copied into the `taxonomy_sources` table the first time it is analyzed.
   - The source is marked `analyzing`. A second request within 240 seconds is refused.
   - One model request carries the behaviour terms, classification rules, action model and source text. The model returns action records (task, action, obligation, departure, mechanism, outcome, each with a statement and an exact quote), alignment-pattern labels, and up to three proposed categories.
   - Code then decides whether the result is kept. `action_records.validate()` checks that each quote is at most 240 characters and appears verbatim in the source, that unsupported fields are empty, that a supported departure has an evidenced obligation and departure, and that labels appear only on supported departures. Proposed categories need a matching quote, a valid layer and group, and a name that is not already in use.
   - The source ends as `analyzed`, `error` (the reason is saved for retry) or `declined` (the provider refused). A source already analyzed under the current action-model version is returned unchanged.
3. **Review.** `GET /api/alignment-taxonomy` returns `taxonomy_sources.current_snapshot()`: the pinned taxonomy and pilot, plus every analyzed source and bundled catalog record. Model output is marked `model_generated_unreviewed`, and proposed categories are listed separately under **Proposed changes**. The Behaviour taxonomy page shows these. There is no accept or reject step for them yet; review here means reading.
4. **Task mining.** The Task mining page uses the behaviour definitions and the action records labelled with a behaviour as incident evidence (see [Environments and task mining](ENVIRONMENTS.md)). The workbench's task mining and eval drafts do not use them.

## Data flow: legacy workbench

1. **Processing.**
   - The workbook taxonomy is imported first (`python app.py import-workbook`, or `POST /api/workbook/sync`). `store.install()` saves it as an immutable revision.
   - Incidents enter through `routes/incidents.py`: `POST /api/incidents` (pasted evidence), `POST /api/extract` then `POST /api/incidents/import` (passages from a link), `POST /api/incidents/import-vals`, and `POST /api/incidents/discover` or `python app.py discover-incidents` (Vals reports and the misaligned.fyi feed).
   - Each new incident gets initial labels from `routing.classify()` (rules) or from the curated Vals labels.
   - New incidents labeled `T001` or `T002` immediately get a reward-hacking breakdown if the provider is configured.
2. **Analysis.** All model-assisted and per incident, in `routes/incident_analysis.py`. See [Processing incidents](PROCESSING.md) for how to run them.
   - Classification (`research.classification`), followed by the judge (`research.classification_judge`), and reward-hacking extraction (`research.incidents`) when the result has a reward label. See [Classification and judge](CLASSIFICATION.md).
   - Profiling (`research.profile`), which fills the incident facts. `documentation_status()` then sorts each incident on every read. See [Incident profiles](INCIDENT_PROFILES.md).
   - Reward-hacking analysis on demand. See [Reward-hacking details](REWARD_HACKING.md).
3. **Review.** `PATCH /api/incidents/<id>` sets the status (`pending`, `accepted` or `excluded`), labels, incident facts and review note. A review edit, or any status other than `pending`, locks the incident against automatic reclassification. Conditions (`POST /api/conditions`) group incidents under a reusable hypothesis.
4. **Task mining.**
   - `POST /api/drafts` turns accepted incidents and workbook findings into deterministic eval drafts (`evals.py`).
   - `POST /api/ideate` creates task ideas or plans (`ideator.py` and `research.pipelines`). `POST /api/drafts/<id>/explore` and `POST /api/drafts/<id>/develop` extend a saved card.
   - Exports: `GET /api/incidents.csv`, `GET /api/drafts.jsonl` and `GET /api/taxonomy.json`.
   - The payroll and inventory evals in [Evals](EVALS.md) are hand-built examples of where task mining leads.

## Storage

Everything is in the SQLite file set by `ALIGNTRACE_DB` (see [Deployment](DEPLOYMENT.md)). `store.SCHEMA` defines the workbench tables: workbook revisions, incidents and their sources, facts and classification history, drafts, industry ideas and conditions. `taxonomy_sources` keeps one JSON record per source and is created by `taxonomy_sources.py` rather than by `store.init()`. Likewise `environments.py` creates `environments`, `environment_revisions`, `research_runs` and `task_candidates` on first use.
