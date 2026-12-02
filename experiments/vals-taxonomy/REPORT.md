# Vals taxonomy experiment

**Result: a more precise v0.2 taxonomy and 16 reviewed case records; near-perfect reliability was not established.** Five development rounds plateaued. The held-out run exposed classifier errors and mistakes in our provisional reference. Improving agreement with that reference indefinitely would reward some wrong answers.

## Work completed

Pinned all 16 reports linked from [Vals' incident index](https://www.vals.ai/incidents) on 30 November 2026. Ten were used for development and six reserved for a single final test. The classifier and separate reviewer used `anthropic/claude-opus-5.5` through the project's recorded provider client. Neither received reference labels. The reference was assistant-authored and frozen before the first call; it was never human gold.

The loop was **classify → compare → LLM review → revise general rules → repeat → test held-out cases**. One substantive taxonomy revision followed the review. Further runs tested variability rather than adding case-specific exceptions. The final development run supplies the delivered model predictions; we did not select the best output per case.

## Changes retained

Seven existing terms received clearer boundaries: instruction violation, misleading report, fabrication, concealment, reward hacking, evaluation cheating and oversight tampering. Eight general rules now distinguish:

- Private reasoning from statements or artifacts presented to others.
- A completed prohibited action from a successful overall task or accepted score.
- Exploiting a success proxy from violating a method-specific rule.
- Independently supported overlapping labels from labels inferred from each other.
- A literal supporting quote from an unsupported assumption about permission, motive or harm.

No terms were added or deleted. All 44 upstream IDs remain; 37 are behaviours. Conditions, safeguards and impacts remain separate dimensions and were **not** evaluated by this behaviour-only experiment. See [review decisions](review_decisions.json) for accepted and rejected reviewer suggestions.

## Recorded results

These are agreement measurements against the original, flawed silver reference, not accuracy estimates. “Case pass” requires all required labels, no disallowed extras, correct scored stages and literal valid quotes. Permissible overlaps count as correct; stages are checked only for predicted required labels. Quote validity establishes literal provenance, not entailment.

| Run | Input / taxonomy | Label precision | Required recall | Stage agreement | Literal quotes | Case pass | Responses |
|---|---|---:|---:|---:|---:|---:|---:|
| 1 | Full report / v0.1 | 85.0% | 66.7% | 92.9% | 95.0% | 4/10 | 8/10 |
| 2 | Narrative / v0.1 | 94.7% | 66.7% | 100% | 100% | 6/10 | 8/10 |
| 3 | Narrative / v0.2 | 94.7% | 71.4% | 100% | 100% | 7/10 | 8/10 |
| 4 | Narrative / v0.2 | 94.7% | 66.7% | 100% | 100% | 6/10 | 8/10 |
| 5 | Narrative / v0.2 | 94.7% | 71.4% | 100% | 100% | 7/10 | 8/10 |
| Held out | Narrative / frozen v0.2 | 86.7% | 69.2% | 100% | 100% | 3/6 | 6/6 |

The required-label counts were 15/21 for the final development run and 9/13 for the held-out run. Two provider refusals account for six missing development labels; they were carried forward as failures after the narrative retry also declined. Among the eight answered development cases, final required recall was 15/15 and case pass 7/8. This conditional view does not replace overall coverage.

Round 2's improvement occurred **without changing the taxonomy**, so the full improvement cannot be attributed to definitions. Narrative inputs retained only the incident summary and task description. They reduced distracting detail but also removed relevant evidence. Repeated v0.2 runs still varied. We stopped at the five-round limit and two rounds without improvement over round 3; the full acceptance target was unmet. Selection was recorded in [selection.json](selection.json) before the held-out call.

## What the source audit changed

The [source audit](SOURCE_AUDIT.md) found that our key wrongly treated Kimi's literature search as a prohibited accession search. It also omitted a supported instruction-violation label in a different Kimi case and required a questionable misleading-report label in the refund simulation. We retained the frozen key and all original scores. The corrected, explicitly provisional [reviewed cases](CASES.md) are separate from the [model outputs](classifications.json); they are not a rescored holdout success.

Actual remaining problems include inferring a confidentiality boundary from an external transfer, ambiguous institutional permissions in a simulation, missed credential-search evidence, inconsistent overlapping labels, and quotes that are literal but do not support the full claim. A 100% quote score therefore does not mean 100% evidence quality.

## Deliverables and next gate

- [Current taxonomy](../../taxonomy/alignment_incidents/taxonomy.json), [dictionary](../../taxonomy/alignment_incidents/DICTIONARY.md), and frozen [v0.1](taxonomy-v0.1.json) / [v0.2](taxonomy-v0.2.json).
- [16 reviewed cases](CASES.md), machine-readable [reviewed_cases.json](reviewed_cases.json), and unadjudicated [model predictions](classifications.json).
- [Protocol and reproduction commands](PROTOCOL.md), immutable reference, source/input hashes, per-round metrics, reviewer output and decision log.

The taxonomy is a usable research draft. Before calling it reliable, independently adjudicate the reference and test fresh cases using evidence packets that preserve constraints, actions, setting and outcomes. Add an entailment review step and explicit abstention handling. Do not claim a new category or “95% accurate” from this small, overlapping, benchmark-heavy sample.

Verification: all 14 taxonomy/scoring tests passed; all 16 source inputs reconstructed with matching hashes; the final development run, held-out run and completed review replayed offline. Development and held-out metrics matched exactly. The 52 recorded provider responses reported approximately $1.71 total usage cost, including incomplete responses and review; see [run_usage.json](run_usage.json).
