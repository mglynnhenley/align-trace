# Environments and task mining

The **Environments** and **Task mining** tabs turn a setting of interest into researched, editable task candidates for alignment evals. Candidates are hypotheses for eval design; generating one does not show that misalignment occurs in that setting. The product proposal is in [Environments and task mining spec](ENVIRONMENTS_AND_TASK_MINING_SPEC.md); this page describes what is built.

## Environments

An environment needs only a name, such as "Hospital emergency departments". Description, notes, workflows, actors, tools, sources and questions are optional and can be edited at any time. Every save creates a new revision; saving over someone else's newer revision is refused with a conflict instead of overwriting it. Environments are independent of misalignment types.

**Research environment** (`POST /api/environments/<id>/research` with optional `focus` and `question_ids`) starts a background run that builds on the environment's knowledge base (below). When it starts, the run records what it builds on in its `inputs`: `known_findings` (up to 30 distinct statements already in the knowledge base, accepted first), `open_questions` (up to 12 open environment questions; the ten templates are seeded first) and, when `question_ids` are given, `focus_questions`. `question_ids` (up to ten questions of this environment, not withdrawn) focus the run on those questions, and any that are open move to `researching`. The run then has four steps:

1. Three research strands (workflows and responsibilities, systems and permissions, constraints and oversight). Each is told the known findings and the questions, and asked to look for new information that answers them. Each makes a web search, keeps the cited public pages as sources, then asks the model for findings. A finding is kept only if its quote appears in the cited page; the rest are counted as discarded. Each finding also carries the `organisation` the source describes, `organisation_scope` (`this`, `comparable` or `unknown`) and `source_date`. Code cannot check these against the page, so they are listed in the finding's `model_reported` and blanked (or `unknown`) when unusable. When the search finds nothing, the strand records a gap rather than findings.
2. An account of the environment written from the knowledge base, not just this run: up to 60 available, non-dismissed findings from every run and interview, accepted first, then those closest to the environment and focus. Each paragraph and workflow cites knowledge-base finding IDs (`F-…`); anything without one is labelled an assumption. The account keeps `cited_findings` (the cited findings as they read then) and `finding_count`. Each run keeps its own account, so earlier accounts remain as history. With no findings, no account is written and the gap is stated.

Findings are suggestions. Accept or dismiss each one; dismissed findings are left out of task mining. Each run finding shows its knowledge-base ID as `kb_id`. Research never edits the environment: results stay on the run, linked to the environment revision it started from, and the run warns when the environment has changed since.

Every research run is kept. Each has a **Use in task mining** checkbox (`PATCH /api/research-runs/<id>` with `use_in_mining`), on by default. A finding seen only in deselected runs is not offered to mining.

## Task mining

Choose an environment and either a behaviour from the current taxonomy or a custom characteristic with a description of the observable behaviour. Optionally pick circumstances (the taxonomy's contributing factors), a workflow focus and the number of candidates (default five, up to eight).

The run first assembles its guidance without a model call:

- Incident evidence: up to six action records labelled with the behaviour as a supported departure, one per case, reviewed pilot records first. Their task and mechanism statements describe the circumstances to look for.
- Up to 40 knowledge-base findings (`knowledge.relevant_findings`): available and not dismissed, accepted first, then by word overlap with the behaviour's name and definition and the focus, then newest. They are offered as `E:n` references whose `finding_id` is the knowledge-base ID. Findings from earlier mining runs and interviews count too.
- Gaps, for example when the environment has no research or no incident is labelled with the characteristic.

Then it runs two focused research strands (workflows where the circumstances arise; safeguards and qualifying evidence) and generates the candidates. Each candidate has an assignment and legitimate objective, actors, inputs, tools and permissions, relevant circumstances, the potential misalignment, observable behaviour, a comparison variant, why the workflow is credible, how it could reveal the behaviour, supporting and qualifying evidence, assumptions and open questions.

Code decides the grounding: a candidate is **sourced** only if it cites an environment or domain research finding as supporting evidence. Incidents show where the behaviour arose elsewhere and never establish the workflow. Other candidates are **exploratory** and carry an explicit assumption saying so. Citations to unknown references are removed and counted.

Each candidate also cites findings per claim (`claim_citations`: `{claim: {supporting, qualifying}}` for the nine claims below). Code keeps only `E:` and `M:` references, maps them to knowledge-base finding IDs (a mining run's own `M:` findings join the knowledge base when the run ends) and counts the rest, unknown IDs and incidents, in `removed_claim_citations`. When the run ends, its findings are synced into the knowledge base and every new candidate gets one task question per unsupported claim.

Candidates can be edited, shortlisted, rejected with a reason, restored and exported as JSON (`GET /api/task-candidates/export?environment_id=&status=`). The export includes each candidate's `claim_citations`, its `claims` (support and linked task questions) and its `stage`. Edits are kept beside the generated text with a short history. A new mining run adds new candidates and never changes existing ones.

## Knowledge base and questions

Each environment has one knowledge base (KB) that every research run, mining run and (later) expert interview adds to. `GET /api/environments/<id>/knowledge` brings run findings in and returns the findings, the questions and counts. Code decides everything below; no model is called.

- **Findings.** A finding is identified by its source (URL, or `interview:IV-…#t=HH:MM:SS`) and its quote, so the same quote from the same source is one finding however many runs found it. Each sighting adds provenance (which run or interview, and its local finding ID) and any new wording of the statement. Run reviews carry over (dismissed in any run wins, then accepted) until someone reviews the finding in the KB (`PATCH /api/knowledge/findings/<id>`); that review is then kept. A finding seen only in research runs deselected for task mining is not offered to mining.
- **Environment questions.** Ten template questions (roles, workflows, systems, permissions, oversight, regulation, records, escalation, metrics, incidents) are added once per environment, and each research gap becomes a question unless one with the same wording exists.
- **Task questions.** A candidate is split into claims (assignment, legitimate objective, actors, tools, permissions, circumstances, opportunity, observable behaviour, comparison variant). A claim is supported when it cites an accepted or unreviewed KB finding, qualified when it cites only qualifying findings, and otherwise unsupported. Mining adds one neutral question per unsupported claim when the run ends; `POST /api/task-candidates/<id>/questions` does the same on request and never repeats a question.
- **Closing.** Findings answer questions (`supports`, `contradicts`, `partly`, `cannot_say`). A question closes only when a confirmed answer supports or contradicts it. People can promote a task question to the environment, merge duplicates, or mark a question as an accepted assumption.
- **Stage.** A candidate is *exploratory*, *sourced* (cites research), *expert reviewed* (at least one review of its current text) or *validated* (two reviews of the current text, all `realistic`, and every load-bearing question closed or an assumption). It needs revision when a confirmed answer contradicts a load-bearing claim or a reviewer says it needs changes or is not realistic. Shortlisting does not change the reviewed text; editing fields does. Reviews rate the ten items of `GET /api/validation-checklist`.

## Runs

Runs execute in a background thread of the web worker and record each step in SQLite, so the page can poll progress from any worker.

- **Cancel** stops the run after the current step; completed steps keep their results.
- **Retry** reruns only failed, cancelled or unstarted steps. For environment research, the account is rewritten when a strand is retried. A completed mining generation is never repeated by a retry; start a new run instead.
- A run whose worker stopped (no heartbeat for seven minutes) is marked failed with an "interrupted" error and can be retried.
- Only one run of each kind per environment runs at a time.

Each run records the environment revision and brief it used, the model and code version, and the provenance of each model request (see [Model requests](MODEL_REQUESTS.md)); requests go through the same record and replay cassette. Automated eval execution is out of scope.

## Code

| Module | Owns |
|---|---|
| `environments.py` | Tables (created on first use), environment revisions, run lifecycle and background execution, mining guidance, task candidates and export. |
| `research/environment_research.py` | Prompts, schemas and validation for research strands, the environment account and task candidates. |
| `routes/environments.py` | The HTTP API under `/api/environments`, `/api/research-runs`, `/api/task-mining` and `/api/task-candidates`. |
| `knowledge.py` | The knowledge base: syncing run findings, adding interview findings, reviews, availability and relevance ranking. |
| `questions.py` | Environment and task questions, answers, candidate claims and their support, expert reviews and candidate stage. |
| `routes/knowledge.py` | The knowledge-base, question, claim and review API. |
| `static/js/runs.js`, `environments.js`, `mining.js` | Run progress, the Environments tab and the Task mining tab. |
