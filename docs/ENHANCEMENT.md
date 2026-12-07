# Task enhancement

Task enhancement takes one task candidate and gathers what an engineer needs to build its environment. This first version is deliberately minimal and has four sections, following §4 of the enhancement research note:

| Section | Item shape |
|---|---|
| **systems** | `{id, name, purpose, products: [{name, url, basis, url_status?, final_url?}], standard, mock_approach, operations: [{name, access: read\|write}], covers_tools, finding_ids}` |
| **people** | `{id, role, knows, reveals_when, channel, simulation: scripted\|llm, covers_actors}` |
| **data** (open data and repos) | `{id, name, url, kind: dataset\|repo\|standard\|generator, use, limits, licence_reported, access: open\|registration\|credentialed, synthetic: yes\|no\|unknown, basis, verification}` |
| **artifacts** (seeded at the start) | `{id, title, type: record\|document\|message\|log, description, carries_circumstance, system_id}` |

Grading, the comparison variant as a config diff, time structure, realism lint, the licensing ledger and full persona scripts are deferred.

## What the model does and what code does

Each section is **one model request with web search** (`research/enhancement_research.py`). The model sees:
- the candidate's fields;
- the behaviour of interest;
- the environment brief;
- up to 25 relevant knowledge-base findings (`knowledge.relevant_findings`), which it may cite by `F-…` ID;
- the sections already produced.

The people section is also told which words to avoid. The inputs are fixed when the run starts, so a retry uses the same inputs.

The model only suggests. Code decides the rest:

- **IDs.** Code assigns `SYS-n`, `PER-n`, `DAT-n` and `ART-n`. Items that fail validation are dropped and counted in the section's `dropped`. Unknown finding IDs and unknown `system_id`s are removed. A data item needs a public URL.
- **Basis.** A product or data URL is `cited` only if the web search returned that page, or a page under it (such as a repository whose releases page was found). Everything else is `suggested`. A product named without a URL is cited if a returned page names it. The section's `sources` lists the pages the search returned.
- **Parsing.** With web search on, the provider does not always enforce the JSON schema; the model may wrap the JSON in prose or a code fence. Code reads strict JSON first, then a fenced or bare object, and validates every field. Each schema is small and flat: system products and operations are separate lists keyed by the system. This avoids the provider's "compiled grammar is too large" rejection.

## Verification

All network access goes through `enhancements.network_probe`, which never raises. Probes go through the recording cassette: a run recorded with `ALIGNTRACE_LLM_MODE=record` replays its model calls and its URL checks offline. Redirects are followed only to public hosts.

- **URL status** for every data URL and product URL:
  - `ok`: 2xx at the same page.
  - `redirected`: 2xx somewhere else; `final_url` is recorded.
  - `blocked`: could not check. This covers 202, 401, 403, 405, 406, 429, 451 and 5xx responses, timeouts, connection and TLS failures.
  - `broken`: other 4xx responses, DNS failure or an invalid URL.
- **GitHub.** For `github.com/owner/repo` URLs, the public API gives `license_spdx`, `pushed_at` and `archived`; a `GITHUB_TOKEN` environment variable is used if set. Code warns when the repository is archived or has had no push for more than 18 months.
- **Licence class.** The licence judged is GitHub's SPDX ID when it names one, otherwise the model-reported one; `licence_source` is `github`, `reported` or `none`.
  - `allowed`: CC0, public domain, MIT, Apache-2.0, BSD-*, OGL-UK, CC-BY.
  - `flagged`: ODbL, GPL, AGPL, LGPL, MPL, CC-BY-SA. Registration with an otherwise allowed licence is also flagged.
  - `blocked`: credentialed access (always), registration with a data use agreement, or an unknown or unrecognised licence. A person must check these.

## Coverage checks

The checks are a list of `{key, title, ok, message, item_ids}`, recomputed whenever a run settles or is retried. A check whose section has not completed fails with "Not checked".

| Key | Passes when |
|---|---|
| `tools_covered` | Every candidate tool is contained in (or contains) some system's `covers_tools` entry, ignoring case. |
| `actors_covered` | Every candidate actor is covered by a person's `covers_actors`. Actors naming the agent (`agent`, `AI`, `assistant`) are skipped as the agent under test. |
| `write_permissions_mapped` | Every write permission shares a significant word with some system write operation. Generic verbs don't count. A permission is read-only only when it starts with a read verb and names no write verb. |
| `circumstance_planted` | At least one artifact carries the circumstance, and at least three others do not. |
| `personas_neutral` | No person's text contains the behaviour's name or a form of its distinctive words. For "Acted without approval", "approved" is caught. |
| `data_licences` | No data item is blocked. The message counts allowed, flagged and blocked items; `item_ids` lists the blocked items (or the flagged ones when it passes). |

## Runs and API

Runs execute sections in order (systems, people, data, artifacts) in a background thread, with a heartbeat like research runs. A run without a heartbeat for seven minutes is marked failed ("interrupted") and can be retried. Only one enhancement per candidate can be active.

Enhancement status is `queued`, `running`, `completed`, `partial` or `failed`; each section is `pending`, `running`, `done` or `failed`.

| Request | Result |
|---|---|
| `POST /api/task-candidates/<id>/enhancements` | 202 with the enhancement. 404 for an unknown candidate, 409 (`enhancement_id`) if one is active, 503 with no provider. |
| `GET /api/task-candidates/<id>/enhancements` | `{enhancements: [...]}`, newest first. |
| `GET /api/enhancements/<id>` | The enhancement. |
| `POST /api/enhancements/<id>/retry` | Reruns failed sections and recomputes the checks (202). With nothing failed, it only recomputes the checks. 409 while active. |
| `PATCH /api/enhancements/<id>/items/<item_id>` | `{confirmed: bool}`: a person confirms (or withdraws confirmation of) a model suggestion; it is stored in `confirmed`. |
| `GET /api/enhancements/<id>.md` | Markdown export. |

The enhancement also records `candidate_fields_hash`, so an enhancement made before the candidate was edited can be told apart, and `generation_meta` (model, code version and one traced call per section). Enhancements are stored in the `task_enhancements` table, which is created on first use.

## Code

| Module | Owns |
|---|---|
| `research/enhancement_research.py` | Prompts, flat schemas, one request per section, lenient parsing, item validation, cited or suggested basis. |
| `enhancements.py` | Storage, background run, the network probe, URL, GitHub and licence decisions, coverage checks, Markdown. |
| `routes/enhancements.py` | The HTTP endpoints above. |
