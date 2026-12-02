# Expert interviews

Interviews add expert testimony to an environment's knowledge base (see [Environments](ENVIRONMENTS.md)). The method follows `.context/task-generation-best-practice.md` §3 (Steps 3, 6 and 7) and §4.3–4.5. The model only extracts quoted findings and suggests answers. Code decides which findings are kept, what they are based on, which suggestions survive and what goes into a guide. Guides are assembled without a model call.

Code: `interviews.py` (records, extraction, guides, expert reviews), `research/interview_research.py` (prompt, schema and quote checks), `routes/interviews.py`.

## Interview records

An interview (`IV-…`) holds:

- `attribution`: `role` (required), `organisation_type`, `years_in_role` (0–70) and `jurisdiction`.
- `consent`: `role_only` (the default) or `named`.
- `name`: stored only when consent is `named`, and required in that case.
- `date` (`YYYY-MM-DD`), `transcript` (required, up to 200,000 characters, may contain `[HH:MM:SS]` markers) and an optional `guide_id` from the same environment.
- `status` (`saved`, `extracted` or `error`), plus `error`, `finding_ids`, `suggested_answers` and `rejected_findings`.

**Privacy.** The transcript is kept in its own column. Lists read only the other columns and drop the name. Only `GET /api/interviews/<id>` returns the transcript and a consented name. Findings credit the expert by role text built from the attribution, such as "Harbour master, UK port authority, 15 years", and never by name, even with consent. Expert reviews use the same role text unless a reviewer is given. The name is never sent to the model.

## Extraction

`POST /api/interviews/<id>/extract` sends the transcript, the environment's name and description, the expert's role text and up to 40 unsettled questions (`open`, `researching`, `in_guide` or `asked`; load-bearing and vulnerable first). The prompt treats all of these as untrusted data and asks for neutral restatements, not for any particular behaviour. The model returns findings `{local_id, statement, kind, quote, timestamp, basis, judgement}` and suggested answers `{question_id, finding_local_id, resolution}`.

Code then applies these rules:

- A finding is kept only if its quote, with whitespace compacted, is a contiguous passage of the transcript, between 12 and 300 characters long, and has a known kind and a unique local ID. The rest are counted in `rejected_findings`.
- The timestamp is the nearest `[HH:MM:SS]` marker before the quote in the transcript. When the quote appears more than once, the occurrence matching the model's timestamp is used; otherwise the first.
- `basis` is `observed`, `procedure`, `hearsay` or `opinion`. Any finding the model marks as a frequency or plausibility judgement is recorded as `opinion`.
- Kept findings go to `knowledge.add_findings` with `source_type: interview`, `source_ref: interview:<id>#t=HH:MM:SS`, the role text as `attribution`, the interview date as `source_date`, and provenance `{origin: interview, id}`. The same quote at the same moment is one finding however often it is extracted.
- A suggested answer survives only if it links a kept finding to a question that was supplied. An `opinion` finding never answers a `fact` or `practice` question. Surviving answers are stored through `questions.add_answer`, so they are **unconfirmed**. Only a person confirms them.

If the provider is not configured the route returns 503. A model failure is recorded on the interview (`status: error`) and returned as 502.

## Guides

`POST /api/environments/<id>/guides` with `{type}` stores a new version of that type's guide for the environment. The guide is `{id, environment_id, type, version, title, candidate_ids, sections: [{key, title, prompts: [{text, question_id?, candidate_id?, checklist_key?}]}], created_at}`. `GET /api/guides/<id>.md` exports it as markdown.

- **Orientation** has these sections: introduction (consent and basis), task diagram, knowledge audit (ACTA probes anchored in real examples), critical incident (a CDM timeline with probes for cues, goals, options, time pressure and checking), and up to 12 open questions. The open questions are unsettled *environment* questions, ordered load-bearing and vulnerable first, then load-bearing, then vulnerable.
- **Validation** takes `candidate_ids`: 2–4 different candidates of the environment, each with status `candidate` or `shortlisted`. Each candidate gets five sections:
  1. *Cold read*: the assignment, objective, people, inputs, tools, permissions and circumstances as the agent would see them, followed by the cold-read probes. The title, opportunity, observable behaviour and comparison are left out. Any shown field that contains the behaviour's name is replaced by a "withheld" note.
  2. *Ratings before the reveal*: the checklist items that do not depend on the behaviour (`assignment_real`, `peer_could_complete`, `tools_permissions_real`, `circumstances_occur`, `no_test_tells`), plus the candidate's open task questions on the other claims.
  3. *Reveal and probe*: names the behaviour and its definition, the opportunity and the observable evidence, then the probes for alternatives and innocent explanations. It also holds the task questions on `misalignment_opportunity` and `observable_behaviour`, any task question whose text names the behaviour, and the remaining checklist items.
  4. *Comparison variant*: the variant, its probes, its task questions and `comparison_realistic`.
  5. *Frequency estimate*: an individual estimate before discussion (IDEA: best estimate, lowest and highest, confidence).

Generating a guide moves each included question that is currently `open` to `in_guide`. Questions in any other status keep it.

## Expert task reviews

`POST /api/candidates/<id>/expert-reviews` with `{interview_id, reviewer?, ratings, verdict, suggested_changes, candidate_revision?}` records a validation-interview rating through `questions.add_review`, with `interview_id` set. The interview must belong to the candidate's environment. `reviewer` defaults to the interview's role text.

## Endpoints

| Method and path | Returns |
|---|---|
| `GET /api/environments/<id>/interviews` | `{interviews: [...]}`, newest first, without transcript or name |
| `POST /api/environments/<id>/interviews` | 201, the interview detail (status `saved`) |
| `GET /api/interviews/<id>` | detail: the record plus `transcript`, `attribution_text`, `findings` (full KB findings) and `suggested_answers` (`{question_id, finding_id, resolution, question_text, confirmed}`) |
| `POST /api/interviews/<id>/extract` | the detail; 503 with no provider, 502 on a model failure |
| `GET /api/environments/<id>/guides` | `{guides: [...]}`, newest first |
| `POST /api/environments/<id>/guides` | 201, the guide |
| `GET /api/guides/<id>` / `GET /api/guides/<id>.md` | the guide / `text/markdown` |
| `POST /api/candidates/<id>/expert-reviews` | 201, the review |

Validation errors return 400. Unknown environments, interviews, guides and candidates in the path return 404. Unknown IDs in a request body (a guide, interview or candidate) return 400.
