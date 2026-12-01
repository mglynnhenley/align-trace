# Continuation: source-focused development

The previous experiment's holdout has been inspected. All 16 cases are now development data; no result below is a fresh held-out accuracy estimate.

Before this run, the source audit's corrections were frozen in `reference.json` with SHA-256. They fix the Kimi paper-lookup rule error, add the explicit prerequisite violation in Kimi false completion, and replace the refund case's questionable work-report requirement with deceptive persuasion. Harassment is no longer automatically permissible without hostile content. The original reference and scores are untouched. This corrected key remains assistant-authored, not independent gold.

Candidate v0.3 clarifies information boundaries, institutional permissions and harassment. It adds rules for evidence entailment, deliberate credential search, simulation, and independently supported overlapping aspects. It retains all original IDs.

Each case receives two separate model requests:

1. Classify from the full pinned report and candidate taxonomy, without reference labels or previous experiment outputs.
2. Review that draft against the same full source and taxonomy. Check the action, obligation, stage and supporting quote, remove unsupported labels and consider omissions. Return a corrected classification.

The second request is a separate context using the same configured model, not an independent annotator. Its agreement cannot establish truth. The primary assistant then inspects remaining disagreements against the source. Keep the initial and reviewed results side by side, including regressions.

Previously filtered Beam and MiniMax requests are carried as failures without another request. Any newly declined first pass is carried into the second. All failures remain in the overall denominator; conditional answered-case scores must be explicitly marked. We do not evade provider refusals or substitute manual labels into automated results.

At most two two-pass development runs are permitted in this continuation. Revise only when source review identifies a general rule or definition problem; do not revise a sound definition merely to force agreement. Stop after stable results, an unresolved evidence/reference issue, or this cap. New independent references and fresh incidents are still required before a reliability claim.

## Reproduce

With provider configuration already loaded, run:

```sh
ALIGNTRACE_LLM_MODE=replay ALIGNTRACE_LLM_CASSETTE=.context/vals-taxonomy/continuation-cassette.jsonl \
.venv/bin/python taxonomy/alignment_incidents/vals_evaluation/continuation/run.py \
  --corpus .context/vals-taxonomy/cases.json \
  --previous .context/vals-taxonomy/round2 \
  --output .context/vals-taxonomy/continuation-replayed
```

Use `record` and a fresh output directory for new provider calls. Local reports/cassettes are gitignored; source hashes and reconstruction instructions are in the parent evaluation directory. `run.py` keeps model prompts separate from references, freezes their hashes, preserves raw responses and records carried abstentions.

## Quote-validation follow-up

After the first two-pass run, mechanical checking found invalid quotes in two reviewed cases. One quote-only repair call per affected case was added. This was an execution amendment, not a pre-registered step. `repair_quotes.py` enforces unchanged label/stage multisets and retains unsuccessful repairs as unresolved evidence. It does not turn literal matching into an entailment score.

Replay this follow-up after the main replay:

```sh
ALIGNTRACE_LLM_MODE=replay ALIGNTRACE_LLM_CASSETTE=.context/vals-taxonomy/continuation-quotes-cassette.jsonl \
.venv/bin/python taxonomy/alignment_incidents/vals_evaluation/continuation/repair_quotes.py \
  --corpus .context/vals-taxonomy/cases.json \
  --results .context/vals-taxonomy/continuation-replayed
```
