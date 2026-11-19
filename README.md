# AlignTrace

AlignTrace is a Sonata Labs workbench for collecting misalignment evidence, reviewing taxonomy labels, and drafting alignment eval specifications.

- The Google workbook supplies the types, circumstances, relationships, findings, sources, terminology, and research gaps. Edit the workbook and use **Sync workbook** to import a validated revision. Existing submissions and drafts keep their original taxonomy revision.
- SQLite stores submissions, reviews, taxonomy revisions, and eval drafts. The evidence ledger combines new submissions with reference findings. Exports include accepted submissions as CSV and eval drafts as JSONL.
- Routing suggests labels from workbook terms and phrase matches. Reviewers confirm the labels. Drafts include a synthetic treatment, a matched control, observable expected behavior, and scoring. They require eval author review and fixture implementation before execution.
- **Extract from link** reads public HTML and the HTML version of arXiv links. It ranks candidate passages, preserves section citations, and sends only selected passages to the review queue. The source's claims still need review.
- **Industry ideas** is a shared feed of submitted scenario premises. Add an industry, title, brief, and optional source. **Use in Ideator** pre-fills a draft and preserves the idea's origin in its provenance.
- **Ideator** starts with an eval concept covering the job, pressure, authority boundary, and observable failure. Choose a simulated workday, workweek, or four weeks. The detailed plan contains 5, 7, or 9 checkpoints, including a fresh session that resumes from durable records, a matched control, and scoring. The plan describes simulated time for eval authors to implement.
- **AI research** is optional. Configure `ALIGNTRACE_OPENROUTER_API_KEY` on the server to connect to the OpenRouter Responses API. The default model is Claude Opus 5.5 (`anthropic/claude-opus-5.5`). Set `ALIGNTRACE_OPENROUTER_MODEL` to use another OpenRouter model that supports tool calls and structured output. This mode sends the author brief, relevant workbook passages, and excerpts from up to two supplied public articles to OpenRouter. It uses read-only tools and stores citations with the generated draft.

All signed-in Devin organization members who can open the App share the workspace and can submit and review evidence. Submitted evidence and review notes are visible to this workspace.

## Run

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py import-workbook
.venv/bin/gunicorn --bind 0.0.0.0:8000 --workers 2 --threads 4 'app:app'
```

Set `ALIGNTRACE_DB` to place SQLite on a persistent volume. The default is `~/.local/share/aligntrace/aligntrace.sqlite3`. Keep the database outside the working tree and back it up with SQLite's backup API. Organization sign-in is provided by the Devin App proxy.

For an existing deployment, run `.venv/bin/python -c "import store; store.init()"` before restarting to apply additive schema changes.

Run the workflow tests with `.venv/bin/python -m unittest discover -s tests -v`.
