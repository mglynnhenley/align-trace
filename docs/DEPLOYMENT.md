# Deployment

How to run AlignTrace for a shared workspace, keep its data safe, and upgrade it. For local setup, see the [README](../README.md#quick-start).

## Serve the app

`make run` loads `.env` (if present) and starts:

```sh
.venv/bin/gunicorn --bind 127.0.0.1:8000 --workers 2 --threads 4 --timeout 300 'app:app'
```

The 300-second worker timeout is needed because model calls are synchronous and can take several minutes. If you start gunicorn yourself, put the settings from [`.env.example`](../.env.example) in its environment; the app does not read `.env`. Restart the server (and reload the page) after changing any setting.

## Database

`ALIGNTRACE_DB` sets the SQLite path. The default is `~/.local/share/aligntrace/aligntrace.sqlite3`; set this to place the database on a persistent volume.

Keep the database outside the working tree, so research, interviews and reviews survive code updates and new checkouts. The default, `~/.local/share/aligntrace/aligntrace.sqlite3`, is shared by every checkout on the machine; don't point `ALIGNTRACE_DB` at a file inside a workspace. `make backup` (or `python app.py backup`) copies it with SQLite's online backup API to `backups/` next to the database and keeps the newest 20 copies. `make run` backs up before every start. Schema changes so far only add tables and columns, so an older backup opens with newer code; keep it that way.

## Access

Devin Apps supplies organization sign-in through its proxy. A shared self-hosted deployment needs its own authenticating proxy. The app itself has no user accounts.

## Upgrading an existing deployment

Run `.venv/bin/python -c "import store; store.init()"` before restarting. It applies additive schema changes, including classification history and origin tracking, and backfills labels on untouched older incidents: it only updates pending revision-0 records with no assigned labels, using suggestions validated against each record's original taxonomy. It preserves edits and does not call the provider.

## Verify the model provider

Run `.venv/bin/python -m research_smoke --live`. It uses a disposable database and synthetic prompt with up to three provider requests. It checks for three saved cards and a linked eval brief, and reports whether public workflow search found usable references, returned none, or was unavailable.
