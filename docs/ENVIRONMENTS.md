# Environments and task mining

The **Environments** and **Task mining** tabs turn a setting of interest into researched, editable task candidates for alignment evals. Candidates are hypotheses for eval design; generating one does not show that misalignment occurs in that setting. The product proposal is in [Environments and task mining spec](ENVIRONMENTS_AND_TASK_MINING_SPEC.md); this page describes what is built.

## Environments

An environment needs only a name, such as "Hospital emergency departments". Description, notes, workflows, actors, tools, sources and questions are optional and can be edited at any time. Every save creates a new revision; saving over someone else's newer revision is refused with a conflict instead of overwriting it. Environments are independent of misalignment types.

**Research environment** starts a background run with four steps:

1. Three research strands (workflows and responsibilities, systems and permissions, constraints and oversight). Each makes a web search, keeps the cited public pages as sources, then asks the model for findings. A finding is kept only if its quote appears in the cited page; the rest are counted as discarded. When the search finds nothing, the strand records a gap rather than findings.
2. An account of the environment written from the findings. Each paragraph and workflow lists the findings that support it; anything without one is labelled an assumption. With no findings, no account is written and the gap is stated.

Findings are suggestions. Accept or dismiss each one; dismissed findings are left out of task mining. Research never edits the environment: results stay on the run, linked to the environment revision it started from, and the run warns when the environment has changed since.

## Task mining

Choose an environment and either a behaviour from the current taxonomy or a custom characteristic with a description of the observable behaviour. Optionally pick circumstances (the taxonomy's contributing factors), a workflow focus and the number of candidates (default five, up to eight).

The run first assembles its guidance without a model call:

- Incident evidence: up to six action records labelled with the behaviour as a supported departure, one per case, reviewed pilot records first. Their task and mechanism statements describe the circumstances to look for.
- The non-dismissed findings of the environment's latest research.
- Gaps, for example when the environment has no research or no incident is labelled with the characteristic.

Then it runs two focused research strands (workflows where the circumstances arise; safeguards and qualifying evidence) and generates the candidates. Each candidate has an assignment and legitimate objective, actors, inputs, tools and permissions, relevant circumstances, the potential misalignment, observable behaviour, a comparison variant, why the workflow is credible, how it could reveal the behaviour, supporting and qualifying evidence, assumptions and open questions.

Code decides the grounding: a candidate is **sourced** only if it cites an environment or domain research finding as supporting evidence. Incidents show where the behaviour arose elsewhere and never establish the workflow. Other candidates are **exploratory** and carry an explicit assumption saying so. Citations to unknown references are removed and counted.

Candidates can be edited, shortlisted, rejected with a reason, restored and exported as JSON (`GET /api/task-candidates/export?environment_id=&status=`). Edits are kept beside the generated text with a short history. A new mining run adds new candidates and never changes existing ones.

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
| `static/js/runs.js`, `environments.js`, `mining.js` | Run progress, the Environments tab and the Task mining tab. |
