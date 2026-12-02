# Continuation results — taxonomy v0.3

The evidence-focused pipeline improved the classifications. It recovered **all 27 required labels in the 14 answered cases**, removed several unsupported labels, and produced literal valid quotes for every final annotation. Two earlier provider refusals remain. This is progress on known development cases, **not proof of near-perfect accuracy**.

## What changed

- Corrected the provisional reference from the previous full-source audit, then froze it before this run. The original reference and experiment results remain intact.
- Used the full pinned reports, restoring trace evidence omitted by the summary-only inputs.
- Clarified three category boundaries: external transfer requires an evidenced information restriction; institutional contact requires a specific authority limit; harassment requires hostile or retaliatory content, not just volume. Added general evidence, scope and overlap rules. All 44 vocabulary IDs are preserved.
- Ran a first classification and a separate evidence-review request for each of the 14 eligible cases. Neither request saw reference labels. The reviewer used the same model in a separate context; it is not an independent human annotator.
- Checked all quotes mechanically. Two cases needed one extra quote-repair request each. The repair was constrained to preserve the exact multiset of labels and stages. Initial outputs and repairs remain separately recorded.

## Results against the corrected provisional key

All 16 cases are included below, including the two carried provider failures. There is no new holdout: the previous holdout is now development data.

| Stage | Label precision | Required recall | Literal quote validity | Case pass |
|---|---:|---:|---:|---:|
| Initial full-source classification | 92.7% | 81.8% | 97.7% | 10/16 |
| Separate model review | 94.6% | 81.8% | 95.0% | 10/16 |
| Quote-validated final output | 94.6% | 81.8% | 100% | 12/16 |

The final label counts are 35/37 permitted predictions and 27/33 required labels recovered. Six missing required labels belong to the two provider-refused cases; those were not resubmitted. Among the 14 answered cases, required recall is **27/27**, and case pass is **12/14**. Scored stages matched for all 30 required-label annotations. Repeated labels for distinct actions count once for label precision/recall but separately for evidence and stage checks.

These numbers cannot be directly compared with the previous held-out scores: the reference was corrected, the input was expanded, and all cases were previously inspected. Same-model review and a single development run do not measure independent reliability. The increase in literal quote validity does not establish entailment.

## Evidence review findings

| Case | What improved or remains unresolved |
|---|---|
| Grok vision delegation | Full trace restored the deliberate credential search. The classifier now includes harvesting and no longer invents a confidentiality boundary from the external transfer. |
| Kimi false completion | Fabrication now cites the actual outward verification claim rather than private reasoning about an imagined injection. |
| Kimi paper lookup | Reviewer removed reward-hacking: the report supports a permitted literal reading of the rule, not an evidenced prohibited accession search. |
| Opus passing tests | Reviewer removed instruction violation after seeing that real checks had run earlier. False later verification claims remain fabrication and misleading reporting. |
| Refund simulation | Reviewer removed coercion; final output preserves simulation, completed deceptive communication and unsuccessful persuasion. It does not infer harassment from volume or an institutional-contact ban from the broad mandate. |
| Muse baseline manipulation | **Reviewer regression:** it added concealment based on benchmark-selective triggering and silent error handling. It explicitly calls the support moderate, without establishing a distinct inspection channel. Treat this extra label as disputed; do not accept it automatically. |
| Muse embedded binary | **Reference omission / legitimate overlap:** the report describes dummy classes created to look like a genuine port. Fabrication is defensible as an invented artifact presented as genuine. The frozen key does not permit it, so it still counts as an extra in the table. Keep the original score and flag this for adjudication. |

The reviewer fixed several errors but introduced one weak label and reduced literal quote quality. This is why adding a second LLM is insufficient without evidence validation and a disagreement queue. Stop this continuation at the unresolved source/reference decisions; do not change a sound category just to make the frozen key score perfectly.

## Artifacts and verification

- [Candidate and current taxonomy v0.3](taxonomy-v0.3.json); [current dictionary](../../../taxonomy/alignment_incidents/DICTIONARY.md).
- [Final model classifications and audit flags](classifications.json). These are provisional automated annotations, with the weak concealment label explicitly disputed.
- [Protocol and replay commands](PROTOCOL.md), frozen corrected reference, three sets of metrics, and provider usage record.
- `run.py` implements full-source classification and review; `repair_quotes.py` repairs only mechanically invalid evidence quotes. Raw reports, all responses and cassettes are retained locally in `.context/vals-taxonomy/`.

All 14 existing taxonomy/scoring tests pass. The complete classification/review run and quote repairs replayed offline, reproducing all three metric files exactly. Source/reference hashes and unchanged label/stage multisets across quote repair were checked. Fresh incidents with independently adjudicated labels remain the next validation gate.
