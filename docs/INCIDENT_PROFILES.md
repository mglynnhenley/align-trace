# Incident profiles and documentation sorting

Profiling fills a workbench incident's core facts from its saved sources, and code then sorts the incident by how well those facts document it. This is part of the [legacy workbench](WORKBENCH.md). To run it in bulk, see [Processing incidents](PROCESSING.md#profile-every-unprofiled-incident).

## Documentation groups

| Group | Rule |
|---|---|
| **Detailed** | Setting, task, actions taken, conditions, and outcome are all recorded. |
| **Partially documented** | Actions are recorded; one or more of the other core facts is missing. |
| **Lead only** | No recorded actions: the sources report a result or allegation without saying what the agent did. |
| **Conflicting accounts** | A conflict between sources is recorded. This takes precedence over the other groups. |
| **Not yet profiled** | No profile has run and no core facts were entered. |

The group is computed deterministically from the saved incident facts on every read (`research.profile.documentation_status`); it is not stored or chosen by the model. The ledger shows the group per incident with filter chips and counts, and the incident view lists the missing facts.

## Profiling

**Profile & sort** (ledger, for unprofiled incidents in the current filters) and **Profile incident** (incident view) make one model call per incident. These buttons are in the workbench interface, which cannot currently be opened in the browser.

The model fills setting, task, expected behaviour, actions taken, conditions, outcome, and conflicts, each with an exact source quote that code checks against the saved evidence, context, and coverage excerpts. It also lists the specific missing information. Unsupported fields stay blank.

Profiling never overwrites a fact a person entered or edited; a refreshed profile only replaces values the previous profile wrote. It does not change labels, review status, or the classification lock.

Requests include the saved evidence, context, and coverage excerpts, never review notes, labels, or curated Vals patterns.

## Command line and API

`python app.py profile-incidents` (or `make profile-incidents`) profiles every unprofiled incident from the command line.

`POST /api/incidents/<id>/profile` takes `{"revision": <current revision>}` and returns the updated record with `documentation: {status, missing}`.

Reviewers can edit `conditions` and `conflicts` like the other incident facts. No schema migration is needed.

## Limits

Quote matching proves the text exists in the sources, not that it supports the field. Thin records are sorted as such, not enriched: profiling reads only what is already saved.
