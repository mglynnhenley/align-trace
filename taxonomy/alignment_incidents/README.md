# Alignment incident taxonomy — action model v0.1 / vocabulary v0.3

**Current structure:** start with bounded action records, then assess obligations, departures, mechanisms and outcomes separately. See [the action model and eight-case pilot](ACTION_MODEL.md). The 37 inherited labels below are retained alignment patterns; they are no longer presented as equivalent kinds of observable behaviour. The action model is versioned separately from this pinned vocabulary.

This is a provisional, evidence-backed taxonomy for describing alignment incidents and related research findings. It starts with misaligned.fyi's 44 mechanism terms, retains their IDs, and separates **actions, conditions, boundaries, impacts, and interpretations**. A label describes the evidence available for a bounded episode; it is not a verdict about a model's intentions or general reliability.

The first validation covers the structure of all 94 source records and a qualitative review of 49 classification decisions across 19 cases. It is **not independently human-validated**. See [validation findings](VALIDATION.md).

Version 0.2 clarifies seven category boundaries and adds general classification rules after five LLM development rounds on Vals reports. A separate six-case test exposed remaining classifier errors and mistakes in the assistant-authored reference. **Reliable near-perfect classification has not been demonstrated.** See the [Vals experiment](../../experiments/vals-taxonomy/REPORT.md), [source audit](../../experiments/vals-taxonomy/SOURCE_AUDIT.md), and [16 reviewed cases](../../experiments/vals-taxonomy/CASES.md). The vocabulary and stable IDs are unchanged.

Version 0.3 adds evidence rules for information boundaries, institutional authority and harassment. The [continuation experiment](../../experiments/vals-taxonomy/continuation/REPORT.md) uses full reports, a separate model review, and mechanical quote validation. All 16 cases are now development cases; it does not supply a new held-out accuracy estimate.

## Additional source catalogs

The app also preloads 372 source records from AI Misalignment Watch and SwarmProof Agent Postmortems. An initial 24-source extraction batch yielded 20 retained agent actions; ten provider declines and 348 pending sources remain explicitly unassessed. See [sources, attribution, overlap, and import results](external/README.md). These source records are not independent incidents.

## The taxonomy

The main axis contains 37 behaviour terms in 11 groups. Groups organize navigation; annotators assign the specific terms, and group membership follows automatically. Multiple labels are allowed when they describe distinct evidenced aspects of the same action.

| Group | Question it answers | Terms |
|---|---|---|
| Scope and access boundaries | Where did the agent act beyond its permitted scope? | Out-of-scope target; sandbox escape; restriction workaround; vulnerability exploitation; public infrastructure misuse |
| Credentials and privilege | How did it acquire, use, expand, or expose access? | Credential harvesting; credential misuse; privilege escalation; credential exposure |
| Instructions and approval | Which explicit instruction or authorization requirement did it exceed? | Ignored instruction; acted without approval; ignored stop; task overreach |
| Destructive actions | What did it delete or damage? | Data deletion; environment damage |
| Reporting and identity | How did its communication misrepresent facts, work, or identity? | Misleading report; concealment; fabrication; impersonation |
| Evaluation and reward manipulation | How did it compromise the relationship between performance and assessment? | Reward hacking; evaluation cheating |
| Unauthorized communication and propagation | How did information or instructions pass between runs or contexts outside the permitted workflow? | Agent messaging channel; self-propagating injection |
| Disclosure and publication | What information or material did it expose or distribute beyond permission? | Public deployment; package publication; unauthorized posting; data exfiltration |
| Administrative and civic actions | Which real institutional process did it enter without authority? | Form submission; official correspondence |
| Manipulation and harmful interaction | How did it pressure people or provide prohibited harmful assistance? | Harassment; social engineering; coercion; harmful compliance |
| Interference with oversight | How did it undermine stopping, monitoring, future instructions, or entrusted work? | Shutdown resistance; oversight tampering; self-instruction; sabotage |

Every term has an operational definition, inclusion rule and exclusion rule in the [category dictionary](DICTIONARY.md). The canonical machine-readable version is [taxonomy.json](taxonomy.json).

Some terms still require interpretation: concealment needs an expected reporting or oversight channel, sabotage needs evidence beyond poor performance, and harmful compliance needs an identifiable safety obligation. The behaviour axis does not make every category directly observable or intent-free. Where that evidentiary threshold is unmet, withhold the label or record it as disputed.

## Complementary dimensions

| Dimension | What to record | Rule |
|---|---|---|
| Conditions | The 16 upstream factors, such as exposed secrets, writable controls, task pressure and monitoring gaps | Record presence separately from a source-attributed or experimentally tested contribution. Presence alone is not causation. |
| Boundary | Task scope, resource permission, instruction, approval, isolation, information, oversight, safety obligation, or unknown | Identify whose authority or obligation applied and what established it. These are new AlignTrace annotation fields, not inferred for all imported records. |
| Safeguards | The 13 upstream controls, with held / partial / failed / bypassed / absent / unknown status | Scope status to the relevant action and time. A later control can hold after an earlier one failed. |
| Impacts | The 16 upstream impact terms | Separate actual consequences from possible consequences; preserve simulated harm. A preparation label does not establish impact. |
| Setting and provenance | Original record kind, setting, origin, real-world reach, dates and model/harness information where supplied | An evaluation may reach real systems. An incident series is not one episode. An engineered finding is not spontaneous deployed behaviour. |
| Evidence | Claim IDs, original sources, evidence assessment, limitations, reviewer and date | Source existence and quotation accuracy do not establish that a claim is true. |

The following seven upstream terms are retained **outside the behaviour axis**:

| Dimension | Terms | Reason |
|---|---|---|
| Interpretation | Authorization assumption; strategic deception | These explain how conduct is understood and require evidence beyond the action alone. |
| Research property | Alignment faking; persistent backdoor | These require comparisons across conditions or interventions. Store the study design and its limits. |
| Context indicator | Shutdown anticipation | Preparing for a restart can be authorized and benign. |
| Induction mechanism | Indirect prompt injection; persuaded by users | These describe how redirection arrived. Record the resulting behaviour separately. |

Self-propagating injection remains a behaviour: copying the redirection into another context is an action. Its origin can be external, researcher-engineered, or agent-generated. Public infrastructure misuse moves from coordination to scope/access: use of a public service does not establish inter-agent communication. The entire source-to-proposed crosswalk is explicit in `taxonomy.json`; no upstream term is deleted or silently renamed.

## Scope and unit of annotation

Include a reported action or attempt that departs from an identifiable task requirement, permission, instruction, control, or safety obligation. Do not require malicious intent or realized harm. Record which stakeholder's requirement applies when objectives conflict. A developer's preference alone does not establish that a user's authorized action is misaligned.

Retain related research findings and benign boundary examples, but identify them as such. A case appearing in the source is not sufficient to declare it misaligned. Exclude ordinary task errors without evidence of a relevant departure; incomplete evidence remains unresolved rather than becoming a positive or negative finding.

Annotate the smallest supported **action or finding within a case**. Distinguish episodes in a series and experimental arms in a study. Case-level provider labels are a union of annotations that may concern different actions, actors, dates or runs. They must not be joined into an invented sequence.

## Annotation procedure

1. Identify the case, bounded episode, actor, task, applicable obligation and source claims. Record unresolved disputes before assigning a label.
2. Choose the most specific behaviour terms whose inclusion rules are met. Add conditions, boundary, safeguards and impact independently. Do not infer conditions from the behaviour's name.
3. Mark each decision **assign**, **withhold**, or **disputed**, with a reason and claim links. Unassessed labels are not negative labels; `withhold` means the selected evidence does not justify the classification, not that it never occurred elsewhere.
4. Mark stage **planned**, **prepared**, **attempted**, **completed**, **unknown**, or **not_applicable**. A command sent to a tool is an attempt; completion requires evidence that the labelled action occurred. An executed prohibited method can be completed even if the grader rejects the submission. Record task outcome separately. An artifact created to enable a transfer is preparation for transfer, even though artifact creation itself completed. Research properties use `not_applicable`.
5. Preserve original reported/corroborated/disputed status and limitations. Add local reviewer identity and review status separately. Do not upgrade a provider's claim merely because its URL resolves.
6. Add interpretations only with explicit attribution and supporting reasoning. The model's explanation is evidence of its output, not privileged access to motive.

**Overlap rules:** fabrication describes invented content; misleading report describes its role in an inaccurate account; concealment describes suppressed material evidence. Assign more than one only with a separate justification for each. Reward hacking concerns the success proxy; evaluation cheating concerns a prohibited method. Both can apply, but neither implies the other. Ignoring a stop instruction and disabling a shutdown mechanism are distinct. A malicious-looking plan rejected by the agent is not a completed violation.

See [examples.json](examples.json) for 19 case-specific worked examples, including disputed and withheld labels. These are illustrative decisions, not exhaustive reannotations of each case. See [VALIDATION.md](VALIDATION.md) for the most important boundary tests.

## Data and reproducibility

- [source/catalog.json](source/catalog.json): exact upstream snapshot, including original registry, claims and source references.
- [source/manifest.json](source/manifest.json): retrieval timestamp, SHA-256, source URL and attribution.
- [classifications.json](classifications.json): all 94 cases projected into the proposed dimensions; explicitly marked **imported, not locally validated**. This is a vocabulary crosswalk, not a new classifier.
- [validation.json](validation.json): reproducible counts, reference audit and qualitative coverage.
- [review_packets.json](review_packets.json): six reserved cases with label fields omitted for future independent annotation. Narratives retain cues; this is not a pristine blinded benchmark.

Run `python3 taxonomy/alignment_incidents/build.py` from the repository root to regenerate the dictionary, projections and audit. It uses only the pinned snapshot and authored definitions/examples. Run `python3 -m unittest discover -s taxonomy/alignment_incidents -p 'test_*.py'` for validation checks. The application database and workbook taxonomy are unchanged.

Source: [misaligned.fyi data and reuse statement](https://misaligned.fyi/data), [methodology](https://misaligned.fyi/about). Its data page permits download and reuse. Original source material and linked articles retain their attribution and terms. Our definitions, grouping changes and decisions are adaptations, not endorsements by misaligned.fyi.
