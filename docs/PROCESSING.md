# Processing incidents

How to run model analysis over incidents today. There are two separate pipelines (see [Architecture](ARCHITECTURE.md)), and they are processed differently:

| Pipeline | Per item | In bulk |
|---|---|---|
| Taxonomy sources (Add data, Behaviour taxonomy) | **Analyze source** in the UI | None. See [the gap below](#gap-no-bulk-path-for-taxonomy-sources). |
| Legacy workbench incidents | HTTP API | `make profile-incidents` for profiles; the classify API one incident per request |

## 1. Give the server an API key

Every model feature needs an OpenRouter key: source analysis, agent classification, profiling, reward-hacking extraction and research.

- Set `ALIGNTRACE_OPENROUTER_API_KEY` or `OPENROUTER_API_KEY`. If both are set, `ALIGNTRACE_OPENROUTER_API_KEY` wins.
- The key must be in the environment of the **server process**. A variable exported in another terminal does not reach a running server.
- The app does not read `.env` itself. `make run`, `make import-workbook` and `make profile-incidents` load `.env` before starting; plain `gunicorn` and `python app.py` do not. Copy `.env.example` to `.env` to start.
- After changing the key, restart the server and reload the page.

Without a key, sources can still be saved, but **Add & analyze** and **Analyze source** are disabled and the Add data page says that analysis needs a model connection on the server. Replay mode (see [Model requests](MODEL_REQUESTS.md)) also counts as a connection.

The other settings are listed in [`.env.example`](../.env.example). To check the provider end to end, see [Deployment](DEPLOYMENT.md#verify-the-model-provider).

## 2. Taxonomy sources: analyze one source at a time

1. Open **Add data**.
2. Add a source if needed: paste text, load a text file, or enter a link and use **Read link**. **Save source** stores it; **Add & analyze** stores it and starts analysis.
3. In **Sources**, each row has one button, depending on its status:
   - **Analyze source**: saved and not yet analyzed. This includes the bundled catalog records.
   - **Retry analysis**: the last attempt failed. The error is shown on the row.
   - **Extract action records**: analyzed under an older result that has no action records.
   - Sources the provider declined have the button disabled.

   The list shows 20 sources at a time; use **Show 20 more sources** to reach the rest.
4. Each click sends one model request (`POST /api/taxonomy-sources/<id>/analyze`) and waits for it, which can take a few minutes. The same source cannot be analyzed again for 240 seconds while a run is in progress. A source already analyzed under the current action-model version is not sent again.
5. When it finishes, follow **See the supporting evidence** to the Evidence view of the Behaviour taxonomy page. Results are labelled as unreviewed model suggestions.

**Imported databases** on the same page shows each bundled catalog's progress: extracted, provider declined, awaiting extraction, in progress, and needing retry.

### Gap: no bulk path for taxonomy sources

There is no way to analyze many taxonomy sources at once. The UI has no "analyze all" button, the API has no batch endpoint, and `app.py` has no command for it. As shipped, 348 of the 372 bundled catalog records are awaiting extraction, and each needs its own click.

The only alternative is to call `POST /api/taxonomy-sources/<id>/analyze` yourself for each source ID, with a JSON body (`{}`) and the `Content-Type: application/json` header. Source IDs are in the `sources` list returned by `GET /api/alignment-taxonomy`. Run these one at a time: each call blocks for the length of a model request.

## 3. Workbench incidents

These incidents live in the SQLite incident tables and use the workbook taxonomy. Import the workbook first:

```sh
make import-workbook
```

The workbench interface (including its **Auto-classify** and **Profile & sort** buttons) is in the code but cannot currently be opened in the browser; see [Workbench components](WORKBENCH.md). Use the command line or the API.

### Profile every unprofiled incident

```sh
make profile-incidents        # or: .venv/bin/python app.py profile-incidents
```

This profiles each incident whose documentation status is `unprofiled`, oldest first, with one model request each. It prints `<incident id>: <status>` for each success and writes failures to stderr. It exits with status 1 if any incident failed. Rerunning skips incidents that are already profiled. What profiling does is described in [Incident profiles](INCIDENT_PROFILES.md).

### Classify incidents

There is no command-line equivalent. Call the API once per incident:

- `POST /api/incidents/classify` with `{"incident_ids": ["<id>"]}`. The array must hold exactly one ID. Locked incidents are skipped rather than failing. This is the request the Auto-classify button sends, once per incident in the current filter.
- `POST /api/incidents/<id>/classify` with `{"revision": <current revision>}`.

Each call runs classification, the judge, and reward-hacking extraction when the result is reward-related, so it can take several minutes. See [Classification and judge](CLASSIFICATION.md).

### Other per-incident calls

- `POST /api/incidents/<id>/profile` with `{"revision": <current revision>}` profiles one incident.
- `POST /api/incidents/<id>/analyze-reward-hacking` with `{"revision": <current revision>}`; see [Reward-hacking details](REWARD_HACKING.md).
- `POST /api/incidents/<id>/judge` with `{"revision": <current revision>}` reruns only the judge.

### Bring in new incidents

```sh
.venv/bin/python app.py discover-incidents
```

This adds the bundled Vals reports and recent misaligned.fyi cases. See [Workbench components](WORKBENCH.md#check-incident-sources). Follow it with `make profile-incidents` to profile what it added.
