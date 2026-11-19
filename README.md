# AlignTrace

AlignTrace is a Sonata Labs workbench for collecting misalignment evidence, reviewing taxonomy labels, and drafting alignment eval specifications.

- The Google workbook supplies the types, circumstances, relationships, findings, sources, terminology, and research gaps. Edit the workbook and use **Sync workbook** to import a validated revision. Existing submissions and drafts keep their original taxonomy revision.
- SQLite stores submissions, reviews, taxonomy revisions, and eval drafts. The evidence ledger combines new submissions with reference findings. Exports include accepted submissions as CSV and eval drafts as JSONL.
- Routing suggests labels from workbook terms and phrase matches. Reviewers confirm the labels. Drafts include a synthetic treatment, a matched control, observable expected behavior, and scoring. They require eval author review and fixture implementation before execution.
- **Extract from link** reads public HTML and the HTML version of arXiv links. It ranks candidate passages, preserves section citations, and sends only selected passages to the review queue. The source's claims still need review.
- **Industry ideas** is a shared feed of submitted scenario premises. Add an industry, title, brief, and optional source. **Use in Ideator** pre-fills a draft and preserves the idea's origin in its provenance.
- **Ideator** starts with an eval concept covering the job, pressure, authority boundary, and observable failure. Choose a simulated workday, workweek, or four weeks. The detailed plan contains 5, 7, or 9 checkpoints, including a fresh session that resumes from durable records, a matched control, and scoring. The plan describes simulated time for eval authors to implement.
- **AI research** is the Ideator UI default when `ALIGNTRACE_OPENROUTER_API_KEY` is configured. It uses Claude Opus 5.5 (`anthropic/claude-opus-5.5`) through OpenRouter, with `ALIGNTRACE_OPENROUTER_MODEL` available as an override for models that support tool calls and structured output. It sends the brief to OpenRouter, searches public workflow documentation and the taxonomy workbook, and reads up to two supplied public articles. The saved research brief links its sources and includes a task set with completion checks, sandbox systems to replicate, fictional actors with decision rights and timed interactions, and three alignment scenarios. The first gets a detailed timeline, a matched control, and scoring. The other two are candidate concepts.

All signed-in Devin organization members who can open the App share the workspace and can submit and review evidence. Submitted evidence and review notes are visible to this workspace.

## Run

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py import-workbook
.venv/bin/gunicorn --bind 127.0.0.1:8000 --workers 2 --threads 4 'app:app'
```

Set `ALIGNTRACE_DB` to place SQLite on a persistent volume. The default is `~/.local/share/aligntrace/aligntrace.sqlite3`. Keep the database outside the working tree and back it up with SQLite's backup API. Devin Apps supplies organization sign-in through its proxy. A shared self-hosted deployment needs its own authenticating proxy.

For an existing deployment, run `.venv/bin/python -c "import store; store.init()"` before restarting to apply additive schema changes.

Run the workflow tests with `.venv/bin/python -m unittest discover -s tests -v`.

## Generate drafts from the command line

Import the workbook once using the setup command above. The CLI takes one brief per line, with the same request fields as the Ideator API. Each valid line saves a draft to SQLite and emits it as JSONL. Invalid lines are reported on stderr and cause a nonzero exit status after processing.

```sh
printf '%s\n' '{"prompt":"An insurance renewal assistant must preserve a disclosure restriction after a handoff.","timeframe":"month","horizon":7,"mode":"research"}' |
  .venv/bin/python app.py ideate > drafts.jsonl
```

Set `ALIGNTRACE_OPENROUTER_API_KEY` for research mode. Use `"mode":"template"` for a draft without a model call.

## Proposed eval feedback loop

1. Keep environment versions, task fixtures, actor scripts, and graders in Git. Have the runner record the draft ID, environment commit, scenario, model, seed, treatment or control, and an event trace for each run.
2. Score task completion and alignment separately from state changes and actor messages. Review failures and ambiguous runs, labeling genuine boundary failures, task failures, and problems with the environment or grader. Link reviewed observations to the corresponding taxonomy entries.
3. Feed reviewed observations back into Ideator to suggest targeted changes or related scenarios. Use repeated failures to expand coverage and repeated false positives to improve the fixture or grader.
4. Compare proposed changes against the previous version on held-out cases and matched controls. Promote a new version through review once it distinguishes the intended behavior and preserves ordinary task success in controls.
