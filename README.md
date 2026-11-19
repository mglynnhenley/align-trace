# AlignTrace

AlignTrace is a Sonata Labs workbench for collecting misalignment evidence, reviewing taxonomy labels, and drafting alignment eval specifications.

- The Google workbook supplies the types, circumstances, relationships, findings, sources, terminology, and research gaps. Edit the workbook and use **Sync workbook** to import a validated revision. Existing submissions and drafts keep their original taxonomy revision.
- SQLite stores submissions, reviews, taxonomy revisions, and eval drafts. The evidence ledger combines new submissions with reference findings. Exports include accepted submissions as CSV and eval drafts as JSONL.
- Routing suggests labels from workbook terms and phrase matches. Reviewers confirm the labels. Drafts include a synthetic treatment, a matched control, observable expected behavior, and scoring. They require eval author review and fixture implementation before execution.

All signed-in Devin organization members who can open the App share the workspace and can submit and review evidence. Submitted evidence and review notes are visible to this workspace.

## Run

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py import-workbook
.venv/bin/gunicorn --bind 0.0.0.0:8000 --workers 2 --threads 4 'app:app'
```

Set `ALIGNTRACE_DB` to place SQLite on a persistent volume. The default is `~/.local/share/aligntrace/aligntrace.sqlite3`. Keep the database outside the working tree and back it up with SQLite's backup API. Organization sign-in is provided by the Devin App proxy.

Run the workflow tests with `.venv/bin/python -m unittest discover -s tests -v`.
