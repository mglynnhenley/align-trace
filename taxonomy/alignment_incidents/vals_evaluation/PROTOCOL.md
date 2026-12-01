# Vals external evaluation protocol

Frozen before the first classification call. Goal: improve practical use of the taxonomy, not maximize agreement by rewriting the answer key.

- Source: 16 reports linked from https://www.vals.ai/incidents, fetched on the date recorded in `sources.json`. Input reports are pinned locally with raw HTML hashes. No locally curated Vals labels enter classifier prompts.
- Split: ten development cases and six held-out cases, listed in `protocol.json`. The author read reports to prepare reference decisions before classification. The holdout is protected from iterative model-output inspection, not from the reference author's knowledge.
- Reference: assistant-authored, evidence-based **silver reference**. Each case has required core labels, permissible overlapping labels, acceptable stages and rationale. It is frozen by SHA-256 before model calls and is not human gold.
- Classifier: the configured AlignTrace OpenRouter model, in separate recorded requests. Only report text, taxonomy definitions and general annotation rules are supplied. Reference labels, split and previous outputs are excluded.
- Review: compare outputs to the frozen reference; use a separate LLM review call to identify evidentiary and definitional problems. Review suggestions do not automatically alter the reference or taxonomy. Record all accepted changes and rejected suggestions.
- Revisions: fix general category boundaries and annotation rules, without case identifiers or answer lists in prompts. Preserve the original taxonomy and every evaluated revision.
- Stop: target reached in two consecutive development runs, two rounds without improvement, or five rounds. Targets: precision and required-label recall ≥95%, scored-stage agreement ≥95%, exact supporting quote validity 100%, and acceptable full-case decisions ≥90%. These are project acceptance criteria, not established scientific standards.
- Holdout: run once after selecting and freezing the taxonomy. Report failures without tuning on them in this experiment. Any later revisions require a new holdout.

## Metrics

Precision = predicted labels that are required or permissible / predicted labels. Required-label recall = required labels found / required labels. Permissible labels do not improve recall and are not false positives. Stage agreement is scored only for predicted required labels with a reference stage. Missing required labels already reduce recall. A case is acceptable only if it has every required label, no disallowed extra labels, no scored-stage error and no quote error. This is not strict exact-set agreement.

Quote validity checks exact substring provenance and the 160-character cap, **not entailment**. The LLM review and manual inspection address entailment separately. No metric establishes motive, factual truth, prevalence, or generalization across the full taxonomy.

Some Vals episodes overlap the misaligned.fyi corpus. This is an external-publisher test of taxonomy application, not guaranteed unseen-event validation. The small sample is dominated by benchmark incidents, and held-out cases include multi-model studies. Do not infer deployment reliability or statistical independence of all cases.

## Reproduction

Use the project virtual environment and configured provider credentials. Full reports and request/response recordings are in `.context/vals-taxonomy/`, outside Git. `sources.json` records URLs and hashes; `reference.json` and versioned taxonomy files are tracked. The evaluation runner accepts a corpus JSON containing `case_id`, `url`, and `text`, and has no network fetching side effects beyond the requested model calls.

Example (with credentials already loaded):

```sh
ALIGNTRACE_LLM_MODE=record ALIGNTRACE_LLM_CASSETTE=.context/vals-taxonomy/new-cassette.jsonl \
.venv/bin/python taxonomy/alignment_incidents/vals_evaluation/evaluate.py \
  --corpus .context/vals-taxonomy/cases.json \
  --taxonomy taxonomy/alignment_incidents/vals_evaluation/taxonomy-v0.1.json \
  --output .context/vals-taxonomy/new-run
```

Use `ALIGNTRACE_LLM_MODE=replay` with the corresponding cassette and unchanged inputs to rerun without provider requests. Output directories cache individual completed cases and reject reuse when the prompt or model differs; use a fresh directory for independent repeated runs.

## Execution amendments and limitations

The bullets above record the original protocol. These changes occurred during execution and are not retroactively described as pre-registered:

1. After the first full-report round, round 2 used only each report's incident summary and task description, stopping before section 2. The same v0.1 taxonomy isolated this input change. Rounds 3–5 and the holdout used that same extraction with v0.2. It omits relevant trace evidence in some cases; see [SOURCE_AUDIT.md](SOURCE_AUDIT.md).
2. Beam and MiniMax returned `content_filter` on both full and narrative inputs. Rounds 3–5 carried these as failures without new calls using `--abstentions-from`. They remain in recall, case-pass and response-rate denominators. A provider failure is never a valid empty-label decision.
3. The first review response exhausted its output limit. Its partial findings informed the draft; a subsequent structured review completed and is retained in `llm_review.json`. Same-model review is not independent validation.
4. Round 5 returned two oversight-tampering annotations for two distinct actions. An unnecessary uniqueness assertion initially interrupted packaging. It was removed, and the recorded response was replayed without a new request. Precision/recall already operate on unique case-term sets; every action's quote and scored stage is still checked. No label was selected or discarded to improve results.
5. Post-holdout source review identified reference errors. The reference hash and scores are unchanged. `reviewed_cases.json` contains separate post-hoc assistant decisions, unsuitable as a held-out accuracy test.

### Rebuild inputs and replay the selected run

Dependencies are the project environment (including Beautiful Soup) and `research.client`. No network access is needed for these commands when the recorded local artifacts are present:

```sh
.venv/bin/python taxonomy/alignment_incidents/vals_evaluation/prepare_corpus.py \
  --raw-dir .context/vals-taxonomy/raw \
  --output-dir .context/vals-taxonomy/reconstructed

ALIGNTRACE_LLM_MODE=replay ALIGNTRACE_LLM_CASSETTE=.context/vals-taxonomy/round5-cassette.jsonl \
.venv/bin/python taxonomy/alignment_incidents/vals_evaluation/evaluate.py \
  --corpus .context/vals-taxonomy/reconstructed/narratives.json \
  --taxonomy taxonomy/alignment_incidents/vals_evaluation/taxonomy-v0.2.json \
  --output .context/vals-taxonomy/replayed-round5 \
  --abstentions-from .context/vals-taxonomy/round2
```

Use `--split holdout`, the holdout cassette and a fresh output directory to replay the held-out test; omit `--abstentions-from`. Keep the configured model equal to the recorded model. For a fresh experiment use `record` and new directories, recognizing that new model calls may produce different outputs.

`prepare_corpus.py --download` can fetch missing HTML, but refuses changed bytes or extraction results. `sources.json` pins full-report and narrative hashes as well as raw HTML hashes. Exact reproduction depends on the original local snapshots and cassettes in the gitignored `.context/vals-taxonomy/` directory; a repository checkout alone does not include them, and live pages may change.

To reproduce the completed review, use `review.py --corpus .../narratives.json --predictions .../round1 --taxonomy .../taxonomy-v0.1.json --output .../review-replay.json` with replay mode and `review2-cassette.jsonl`.

Offline checks:

```sh
.venv/bin/python -m unittest discover -s taxonomy/alignment_incidents -p 'test_*.py'
.venv/bin/python -m unittest discover -s taxonomy/alignment_incidents/vals_evaluation -p 'test_*.py'
```
