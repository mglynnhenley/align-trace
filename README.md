# AlignTrace

AlignTrace connects evidence of AI misalignment to realistic tasks worth evaluating. It builds an evidence-backed behaviour taxonomy from incident reports, then mines task ideas for alignment evals from researched environments. The interface has four pages:

- **Add data** accepts pasted text, text files, or a public web link. Save a source, then analyze it to suggest existing categories and evidence-backed additions.
- **Behaviour taxonomy** defaults to neutral action families, with Alignment patterns, All patterns, Evidence, and Proposed changes views. Each new extraction separates task, action, obligation, departure, mechanism and outcome with field-specific evidence. See the [action model and eight-case pilot](taxonomy/alignment_incidents/ACTION_MODEL.md).
- **Environments** holds settings where agents could do work, such as "Hospital emergency departments". A name is enough to start; add notes, sources and questions, then launch background research into the setting's workflows, systems, permissions and constraints. Findings keep their source quotes, can be accepted or dismissed, and never overwrite your notes.
- **Task mining** pairs an environment with a taxonomy behaviour or a custom characteristic. It runs focused domain research, guided by labelled incidents and the environment's findings, then generates editable task candidates (five by default). Each candidate states its assignment, legitimate objective, circumstances, observable behaviour and comparison variant, with supporting and qualifying evidence. Candidates are marked sourced only when research establishes the workflow; otherwise they are exploratory and list their assumptions. Shortlist, reject, edit and export them as JSON. See [Environments and task mining](docs/ENVIRONMENTS.md).

The packaged taxonomy and supporting examples load without a workbook or model call. Two additional public catalogs are preloaded: AI Misalignment Watch and SwarmProof Agent Postmortems (372 source records). Database filters, extraction status and shared-report warnings distinguish imported accounts from reviewed examples. See the [import report and reuse credits](taxonomy/alignment_incidents/external/README.md).

New sources, environments, research runs and task candidates are saved in the workspace SQLite database. Analysis sends the source text and category definitions to the configured model provider; environment research and task mining send the environment's description, notes and questions, and search the public web. Supporting quotations are checked against the saved source; model suggestions remain visibly unreviewed, and proposed categories do not overwrite the established taxonomy.

AlignTrace began as Sonata Labs' task-mining workbench. The workbench's own task mining, eval workflows, and other features are deferred and absent from navigation; see [Workbench components](docs/WORKBENCH.md).

All signed-in Devin organization members who can open the App share the workspace and can submit and review evidence. Submitted evidence and review notes are visible to this workspace.

## Quick start

```sh
make install          # create .venv and install dependencies
cp .env.example .env  # then add your OpenRouter key
make run              # serve on http://127.0.0.1:8000
make test             # run the test suite
```

`make import-workbook` is only needed for the [workbench components](docs/WORKBENCH.md). Other targets are listed in [Development](docs/DEVELOPMENT.md).

## Configuration

Settings are environment variables, listed with their defaults in [`.env.example`](.env.example). The app reads them from the **server process environment** and does not load `.env` itself; `make run`, `make import-workbook` and `make profile-incidents` load it for you. Restart the server (and reload the page) after changing a setting.

Model features (source analysis, environment research and task mining) need `ALIGNTRACE_OPENROUTER_API_KEY` or `OPENROUTER_API_KEY`. See [Processing incidents](docs/PROCESSING.md#1-give-the-server-an-api-key).

## Documentation

- [Architecture](docs/ARCHITECTURE.md): module map and data flow through processing, analysis, review and task mining.
- [Environments and task mining](docs/ENVIRONMENTS.md): environments, background research runs, and research-driven task candidates.
- [Processing incidents](docs/PROCESSING.md): how to run model analysis today, per source and in bulk.
- [Deployment](docs/DEPLOYMENT.md): serving, the database, access, upgrades, and checking the model provider.
- [Development](docs/DEVELOPMENT.md): make targets, tests, linting and CI.
- [Model requests](docs/MODEL_REQUESTS.md): provenance, recording and replay.
- Legacy workbench:
  - [Workbench components](docs/WORKBENCH.md)
  - [Classification and judge](docs/CLASSIFICATION.md)
  - [Incident profiles and documentation sorting](docs/INCIDENT_PROFILES.md)
  - [Reward-hacking incident details](docs/REWARD_HACKING.md)
  - [Evals](docs/EVALS.md)
- Taxonomy: [overview](taxonomy/alignment_incidents/README.md), [category dictionary](taxonomy/alignment_incidents/DICTIONARY.md), [action model](taxonomy/alignment_incidents/ACTION_MODEL.md), [validation](taxonomy/alignment_incidents/VALIDATION.md), [external catalogs](taxonomy/alignment_incidents/external/README.md).
