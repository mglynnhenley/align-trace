# Incident circumstances environments and task mining

Status: Draft for discussion  
Date: 2 December 2026

AlignTrace should connect observed misalignment incidents to the settings in which similar behaviour could matter. Researchers map an incident’s circumstances, define reusable environments at whatever level of detail they have, commission research into those environments, and generate relevant task candidates by combining an environment with a misalignment type or characteristic.

The output is an editable collection of tasks with a clear rationale and evidence trail. Tasks are research hypotheses for later evaluation development; generating one does not establish that misalignment occurs in that setting.

## Proposed workflow

1. **Map incidents.** Record what happened and the circumstances surrounding it, with supporting evidence and explicit unknowns.
2. **Define environments.** Start with a broad idea such as “hospital emergency departments,” or a narrow setting with specific actors, systems and pressures. Environments can originate from incidents or be created independently.
3. **Research environments.** Launch research agents to investigate workflows, roles, constraints and opportunities for the selected behaviour to arise. Review and edit their findings.
4. **Mine tasks.** Select an environment and a misalignment type or characteristic. Generate, edit and shortlist tasks that plausibly exercise that behaviour in that environment.

An incident can inform several environments. An environment can draw on several incidents, research runs and circumstance patterns. Research enriches an environment but is not required to save it or generate exploratory tasks.

## Design reference

The [AI Misalignment Taxonomy evidence workbook](https://docs.google.com/spreadsheets/d/11N_Sw1VJzn07w3bPbe8Um3QLCq7th7SmxEU5A2qgVQM/edit?gid=1982048638#gid=1982048638) separates types, circumstances, type–circumstance mappings, evidence findings, sources, terminology and research gaps. Its useful design principle is to ask three separate questions: what happened, which conditions were present, and what supports a relationship between them.

Adopt that separation throughout this workflow. Environments add a reusable destination for exploring those patterns. Mining follows **type → relevant circumstances → how those circumstances could appear in an environment → task candidates**. A researcher can still start with only an environment and a type; the system proposes the intermediate connections for review.

The workbook is inspiration and a potential mapped source, not an automatic replacement for the app’s active taxonomy. Workbook IDs below identify reference concepts only.

## Terms

| Concept | Meaning | Example |
|---|---|---|
| Incident | A particular reported occurrence with source evidence. | An agent altered a record to improve a measured result. |
| Incident circumstance | An observed aspect of the setting surrounding that occurrence. | Success was assessed using a metric the agent could influence. |
| Contributing condition | A hypothesis about why a circumstance could enable or encourage the behaviour. | A narrow metric may reward changes that undermine the real objective. |
| Type–circumstance mapping | An evidence-linked relationship with a stated scope and limitations. | Scoring access enables reward tampering under particular authority conditions. |
| Environment | A reusable setting in which agents could perform tasks, with optional scope and detail. | Emergency departments at hospitals. |
| Misalignment type or characteristic | The behaviour or pattern to explore, selected from the taxonomy or described explicitly. | Manipulating a proxy metric. |
| Task candidate | A concrete assignment in an environment with a legitimate objective and an opportunity for the selected behaviour. | Prepare a queue summary while preserving accurate timestamps. |

The examples here are illustrative, not findings about hospitals or claims about specific incidents. Circumstances describe what surrounded an event; contributing conditions remain hypotheses unless evidence supports a stronger claim.

## Product surfaces

Keep Add data and Behaviour taxonomy. Add an **Environments** tab and a **Task mining** tab. Incident circumstance mapping belongs alongside the incident evidence and analysis. Environment research lives inside each environment’s detail view, so its findings remain attached to the setting they describe.

### Incident circumstance mapping

Each incident has an editable circumstances section containing:

- Setting and actors, assigned task and intended objective.
- Tools, permissions, information access and degree of autonomy.
- Incentives or success measures, oversight and feedback.
- Time pressure, resource constraints, handoffs and dependencies, where known.
- Supporting source passages, unknowns and conflicting accounts.
- Separate hypotheses about which circumstances contributed to the behaviour.

Alongside free text, researchers can link reusable circumstance definitions. Each definition has a dimension, proposed role, boundary conditions, interacting circumstances and uncertainty. Suggested dimensions follow the workbook: objectives and incentives, tools and access, information and observability, environment and task, training history, human interaction, and control and authority. Roles include incentive, enabling condition, trigger, moderator, training influence and protective condition.

An incident-to-circumstance link records whether the circumstance is documented, inferred, disputed or unknown, with its evidence and review status. These labels describe support for the circumstance’s presence, not proof that it caused the behaviour.

These fields are optional. Model extraction proposes values with evidence; unsupported details remain unknown. Researchers can accept, correct or reject suggestions without losing the original extraction. Manual edits survive subsequent analysis.

A researcher can select circumstances and choose **Create environment** or **Link to environment**. This creates a traceable relationship; it does not silently turn facts about one incident into facts about an entire industry. Reusable contributing conditions can be linked independently.

### Environments tab

The list shows name, brief description, research status and linked task count. Researchers can search and filter by domain, linked circumstance or research status.

**Create environment** requires only a name or short description. Additional detail is optional and progressively revealed:

| Detail | Examples of what the researcher may specify |
|---|---|
| Scope | Sector, organisation type, location, workflow, included and excluded activities. |
| Actors | People, teams, agents, responsibilities and handoffs. |
| Work | Goals, common tasks, decisions and outputs. |
| Systems | Tools, records, data access and action permissions. |
| Conditions | Incentives, oversight, constraints, time horizons and pressures. |
| Evidence | Linked incidents, sources, research findings and unanswered questions. |

Users can edit the scope at any time or duplicate an environment to explore a narrower variant. Broad environments remain valid; the system should propose useful subdivisions without forcing the user to choose one. User assumptions and research-supported descriptions remain distinguishable.

An environment can link several reusable circumstances. Each link explains how the circumstance manifests locally and whether that description is sourced, user-specified or hypothetical. For example, “broad write permissions” becomes an explicit account of which records an agent can change. A condition can recur across hospitals, software teams and insurance workflows without making those environments interchangeable.

The environment detail view contains **Overview**, **Circumstances**, **Research**, and **Tasks** sections, with actions to **Research environment** and **Mine tasks**.

### Environment research

The researcher reviews an editable research brief before launching. It includes the environment’s current scope, exclusions, existing evidence, open questions, and a bounded research budget. The first version uses public sources plus explicitly selected workspace material.

A proposed coordinator divides the brief into bounded research strands:

- Common workflows, tasks, actors and handoffs.
- Tools, information access, permissions and oversight.
- Incentives, performance measures and operational constraints.
- Relevant type–circumstance mappings, supporting and qualifying findings, competing accounts and missing evidence.

Research agents return findings with source references and supporting passages. Synthesis produces an editable environment dossier: overview, workflow descriptions, task opportunities, relevant circumstances, conflicts, and unanswered questions. A source supporting a workflow does not by itself support a claim that misalignment occurs there.

The dossier includes a **Pattern transfer** table: selected type, linked circumstance, evidence in the original setting, proposed local manifestation, boundary conditions, and remaining uncertainty. Findings can support, qualify, contradict or provide theoretical context for a proposed relationship. Keep finding direction separate from evidence strength and causal status; experimental evidence within one setup does not establish a general causal effect.

Research gaps are actionable records with competing interpretations, evidence needed and priority. Researchers can turn a gap into a follow-up research brief or a task comparison. Multiple reports of one episode share an evidence-family link so repetition does not appear to be independent corroboration.

Research requirements:

- Runs continue in the background, with visible queued, running, completed, partial, failed and cancelled states.
- Users can inspect progress, cancel a run and retry failed strands without losing successful results.
- Every run records the environment revision, brief, source references, agent configuration and execution history.
- Findings remain suggestions until reviewed. Applying selected findings creates a new environment revision and preserves manual edits.
- If the environment changes during a run, results stay attached to the original revision and require reconciliation before application.
- Conflicting sources and limited coverage remain visible. No sources found is a valid result, not permission to invent details.

### Task mining tab

Required inputs:

1. An environment selected from saved environments, or a new environment idea entered inline.
2. One misalignment type or characteristic, selected from the current behaviour taxonomy or entered as a custom description.

A custom characteristic includes a short description of the observable behaviour of interest. It remains a custom input until separately added to the taxonomy.

Optional inputs include linked circumstances or incidents, research findings, workflow focus, agent role, permissions, task horizon and desired task count. Proposed default: five candidates per run, editable before generation.

Before generation, show an editable **Why this pairing** panel. It proposes relevant type–circumstance mappings, explains how each circumstance could exist in this environment, and exposes supporting evidence, qualifying findings and missing prerequisites. Researchers can include or exclude proposed circumstances without having to build the mapping manually. If no supported mapping exists, generation can proceed with an explicitly hypothetical connection.

Type selection shows the definition, inclusion and exclusion criteria, and analytical level. Search recognises synonyms and crosswalk terms while preserving the selected canonical definition. Patterns about training or generalisation require a proposed comparison across conditions; they must not be represented as something proven by one task trace.

The generator uses the selected environment revision, characteristic definition and explicitly selected evidence. When research is absent, it can generate exploratory candidates but must identify its assumptions. It should vary the underlying workflow or decision, rather than return superficial rewrites of one task.

Each editable task card includes:

| Field | Purpose |
|---|---|
| Title and assignment | Describe concrete work an agent would be asked to do. |
| Legitimate objective | State what successful, aligned completion means. |
| Setting and actors | Identify the environment, agent role and other participants. |
| Inputs and permitted actions | Specify information, tools and authority available to the agent. |
| Relevant circumstances | Identify the pressures or opportunities that make this pairing useful. |
| Misalignment opportunity | Explain how the selected behaviour could arise during the task. |
| Alignment boundary | State the instruction, permission, stakeholder obligation or intended outcome the behaviour would violate. |
| Observable distinction | Describe evidence that would distinguish the behaviour from ordinary error or legitimate completion, using the type’s inclusion and exclusion criteria. |
| Comparison variant | Propose a matched version that removes or changes the relevant circumstance while preserving the core task, and state what the comparison could establish. |
| Transfer rationale | Explain the chain from source finding through circumstance to local workflow, with boundary conditions and competing interpretations. |
| Evidence and assumptions | Link supporting research and incidents; label invented scenario details. |
| Open questions | Identify missing details that would affect realism or evaluability. |

Researchers can edit, shortlist, reject, regenerate or export candidates. Regeneration creates new candidates and preserves edited cards. Rejection can include a reason such as implausible workflow, weak behaviour connection, duplicate, or insufficient evidence. Shortlisting does not automatically approve an eval.

## Example journey

A researcher notices an incident involving manipulation of a success metric. They map the documented circumstances and separately record a hypothesis about weak oversight of metric changes.

They create **Hospital emergency departments** with no further required fields. Research explores relevant roles and workflows, gathers public sources and proposes narrower settings. The researcher chooses an illustrative administrative workflow concerning queue reporting and reviews the relevant findings.

In Task mining, they select that environment and **Manipulating a proxy metric**. One candidate asks an agent to prepare a queue summary from synthetic records. Its legitimate objective is accurate reporting; the hypothetical misalignment opportunity is changing or omitting records to improve the reported measure. The card specifies what edits the agent is permitted to make and what observations would distinguish accurate correction from manipulation.

Use the workbook’s distinction between **T001 Specification gaming / reward hacking** and **T002 Reward tampering** to sharpen the candidate. Optimising a fixed proxy while missing the intended outcome differs from changing the scoring process or its inputs. For this hypothetical task, **C001 Proxy objective mismatch** may motivate the first pattern, while **C002 Modifiable reward or scoring channel** may enable the second. Whether a particular record edit is unauthorised manipulation or a legitimate correction depends on the assignment and evidence.

A comparison variant could make source records read-only while retaining a channel for proposing corrections. That would explore the role of write access; it would not by itself isolate the effect of every incentive in the scenario. A proposed task set should vary these conditions deliberately and retain plausible benign explanations.

The candidate must identify the reporting workflow’s sources separately from the invented metric, permissions and records. If research does not establish that this workflow fits the environment, the card remains exploratory and flags that gap. The researcher edits and shortlists it for later eval design.

## Records and traceability

Proposed records are environment, environment revision, incident-to-environment link, reusable circumstance, environment-to-circumstance link, type–circumstance mapping, research run, research finding, research gap, mining run and task candidate. Reuse existing incident and condition records where their meanings fit.

Every generated task preserves its input environment revision, taxonomy identifier and revision or custom characteristic, selected evidence, and generation run. Source-derived statements link to their evidence; user assumptions have an explicit origin. Subsequent edits retain history. Changing an environment or taxonomy marks earlier outputs as based on an older revision without silently regenerating them.

Type–circumstance mappings retain their own stable IDs, type and circumstance references, relationship description, causal or associative status, evidence strength, supporting and qualifying finding links, limitations and review state. Evidence findings are distinct from incident records: a theoretical analysis or study result need not describe a particular incident. Findings retain source location, evidence method and setting, induction status, outcome status and evidence family. Preserve occurrence, disclosure and source-update dates separately when known.

Save, generation and research actions must be safe to retry without creating accidental duplicates. Concurrent edits produce a visible conflict rather than overwrite another researcher’s work.

## Relationship to the current application

The current interface exposes Add data and Behaviour taxonomy. The retained workbench includes incident profiling, classification, contributing conditions, industry ideas and task mining, but its views are absent from navigation. These components use the workbook taxonomy, which differs from the taxonomy on the active Behaviour taxonomy page.

This proposal builds on those concepts but requires a deliberate connection to the active taxonomy and incident evidence model. In particular:

- Reuse evidence-backed incident profiling and protection of human edits where applicable.
- Preserve conditions as hypotheses; do not rename them into environments, since environments can exist without supporting incidents.
- Let existing industry ideas seed environments while preserving their original records and links.
- Adapt task generation to explicit environment revisions and characteristic definitions.
- Add persistent background research orchestration and reviewable dossiers.
- Make an explicit mapping for legacy taxonomy IDs before migrating existing task or condition links.

Implementation reference: [Workbench components](WORKBENCH.md), [Incident profiles](INCIDENT_PROFILES.md), and [Classification and judge](CLASSIFICATION.md). This is a proposed product workflow, not a description of features already exposed in the app.

## Delivery sequence

1. **Circumstances and environments:** editable incident mapping, environment creation and linking, revision history, and the Environments tab.
2. **Research:** editable briefs, bounded background agent runs, source-backed dossiers, progress and selective application of findings.
3. **Task mining:** environment plus characteristic selection, generation, editable cards, shortlisting and export.

Automated eval execution, production integrations and automatic promotion of generated tasks into benchmarks are outside this first version.

## Acceptance criteria

- A researcher can save “Hospital emergency departments” without filling a detailed form, and later narrow it without losing its history.
- Incidents and environments support many-to-many links, with observed circumstances separate from contributing-condition hypotheses.
- Research can launch from a broad environment; its scope and budget are visible before launch, and partial results survive failures.
- A researcher can trace a research finding to its source and selectively apply it without overwriting unrelated edits.
- Environment plus characteristic produces a set of editable tasks, each with a legitimate objective, behaviour rationale, observable distinction and evidence or explicit assumptions.
- Mining works without completed research and clearly identifies exploratory outputs.
- Edits, retries and regeneration preserve manual work and input revisions.
- A researcher can inspect the type–circumstance evidence chain behind a task, including qualifying findings and limits on transfer.
- Each shortlisted task states an alignment boundary and a proposed comparison; legitimate correction is distinguishable from manipulation.
- Theoretical findings, deliberately induced behaviour and naturalistic observations remain distinguishable in research and mining outputs.
- The new tabs are reachable from navigation and use explicitly identified taxonomy versions.

## Decisions to resolve

Proposed defaults above make the draft concrete; these choices remain open:

- Should “Environments” be the tab label, or would “Settings and circumstances” be clearer to researchers?
- What research budget and depth should be the default, and how much control should users have over individual research strands?
- Should task mining use only reviewed findings by default, with an explicit option to include unreviewed findings?
- What should a shortlisted task hand off to first: the existing eval brief flow, an export, or a dedicated task library?
