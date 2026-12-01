# Additional public databases

Two additional catalogs are preloaded alongside the existing vocabulary and pilot. Attribution and reuse terms travel with each source record and appear in the interface. These records are not independent incidents, verified violations, or a prevalence sample.

| Catalog | Pinned records | Reuse basis | Import scope |
|---|---:|---|---|
| [AI Misalignment Watch](https://misalignmentwatch.com/data) | 191 | The published JSON says free to use with credit; original reports retain their publishers' rights. | Entire incident export. Includes deployed activity, evaluations and aggregate research findings. |
| [SwarmProof Agent Postmortems](https://github.com/swarmproof/agent-postmortems) | 181 | Incident data under [CC BY 4.0](https://github.com/swarmproof/agent-postmortems/blob/5eca1e12c03f9a739d36d66f223a495286e744e7/LICENSE-DATA). | Entire incident export at commit `5eca1e12c03f9a739d36d66f223a495286e744e7`. Realized incidents and demonstrated hazards remain distinguished. |

Original JSON exports and retrieval metadata are under `source/`. The manifest records the resolved download URL, retrieval time, byte length and SHA-256. `imports.json` contains normalized evidence packets, provenance, statuses, model output and the frozen batch selection. `import_review.json` records the import-specific scope/evidence adjustments. Linked original articles were not bulk copied or independently verified.

## Other sources surveyed

- [AI Incident Database](https://incidentdatabase.ai/research/snapshots/): a valuable broader collection of AI harms, with official snapshots. Its [terms](https://incidentdatabase.ai/terms-of-use/) distinguish licensed database collections from excluded report text. Not imported in this batch; broader harms need relevance screening, and existing catalogs link some of its records.
- [Agent Governance](https://agentgovernance.org/incidents): 21 records. Its [terms](https://agentgovernance.org/terms) identify some entries as constructed illustrative cases and restrict automated bulk retrieval. Not imported.
- [Vienna Agentic Incidents Database](https://vaiddb.org/): 40 reported records. Considerable overlap with the starting corpus; the examined pages did not supply a clear bulk-reuse grant. Not imported.
- [AIAAIC](https://www.aiaaic.org/aiaaic-repository/user-guide): broad AI/algorithmic harms. Its published guide places additional restrictions on adaptation and redistribution. Not imported.

This is a source survey, not a claim that the other collections lack useful evidence.

## What was actually analyzed

A deterministic, non-random batch of **24 source records** was selected across both catalogs and six action-oriented keyword buckets. Selection preferred concrete public Watch incidents and reports not already linked by the original catalog; catalog announcements were excluded from selection. The selection rule and IDs are preserved in `imports.json`. No severity ranking or expected classifier label was used as a reference answer.

- 14 model responses completed and yielded **20 retained agent action records**: seven supported departures, one boundary-respecting action and twelve actions with insufficient evidence of the governing obligation.
- Ten sources were declined by the configured model provider. They remain visible with no model annotations and are not retried by the batch importer.
- The other **348 sources are loaded but awaiting extraction**. Empty label lists for these sources are unassessed, not negative findings.
- Five category proposals remain separate and unvalidated. No established category was added or changed automatically.

Inputs consisted of selected narrative/context fields from database accounts. Upstream severity, failure-class labels, inferred root causes and recommended controls were omitted from model inputs. Supporting quotations establish literal presence in those database accounts, not truth or entailment against the underlying event.

The completed outputs received a bounded scope/format check: six human/vendor response units were excluded; one unsupported outcome statement was cleared; one unrecognized proposed group was left unassigned. Every adjustment and original value is retained in `import_review.json`. No remaining label or stage was rewritten. Raw provider responses and refusals are recorded privately in `.context/external-catalogs-cassette.jsonl`. This is not independent human validation or a held-out accuracy result.

## Overlap

130 imported records share at least one canonical reporting URL with another imported record or the original catalog. These are **possible overlaps**, not duplicate-event findings. A single report can contain several actions, episodes or studies, so shared links do not automatically merge records. Conversely, distinct URLs do not prove distinct events. The interface shows related source records and states that source counts are not independent corroboration.

## Reproduce and extend

Rebuild from the pinned exports, preserving any existing packaged analyses or local import database results, without fetching the network or calling a model:

```sh
PYTHONPATH=. .venv/bin/python taxonomy/alignment_incidents/external/import_catalogs.py
```

To explicitly refresh downloads, run `fetch_catalogs.py`, then rebuild. Watch is a mutable export; refreshing it produces a new pinned hash. SwarmProof is pinned to the commit above.

To analyze the initial selected batch, use `--analyze-limit 24 --workers 3` with the provider environment loaded. Completed and declined records are skipped. Increasing the limit selects additional records; individual pending imports can also be analyzed in Add data. Model requests require credentials; browsing and exporting the preloaded results do not. The importer uses an isolated `.context/external-taxonomy.sqlite3` by default. It does not write imported records to the user's workspace database; on-demand analysis copies just the selected source into that database and overrides its packaged result without duplicating it.

Validation: `python -m unittest tests.test_external_catalogs tests.test_taxonomy_sources tests.test_action_records tests.test_alignment_taxonomy_ui`. Checks cover pin hashes, identifiers, evidence, retained statuses, shared-source flags, model refusals and the on-demand copy/override path.
