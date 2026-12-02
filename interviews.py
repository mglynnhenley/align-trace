"""Expert interviews: records, findings extracted from transcripts, interview guides and expert task reviews.

An interview's transcript and the expert's name are private: lists and exports never include them, and findings
credit the expert by role only ("Harbour master, UK port authority, 15 years"). The model extracts findings with
quotes and suggests answers; code keeps only quotes found in the transcript, stores suggestions unconfirmed, and
assembles guides without a model call.
"""

import json
import re
import time
import uuid
from contextlib import closing
from datetime import date

import environments
import knowledge
import questions
from knowledge import choice, clean_text
from research import interview_research as ir
from research.errors import ResearchError
from workbook import now

SCHEMA = """
CREATE TABLE IF NOT EXISTS interviews (
    id TEXT PRIMARY KEY, environment_id TEXT NOT NULL REFERENCES environments(id) ON DELETE CASCADE,
    status TEXT NOT NULL, data TEXT NOT NULL, transcript TEXT NOT NULL, created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS interviews_environment ON interviews(environment_id, created_at);
CREATE TABLE IF NOT EXISTS interview_guides (
    id TEXT PRIMARY KEY, environment_id TEXT NOT NULL REFERENCES environments(id) ON DELETE CASCADE,
    type TEXT NOT NULL, version INTEGER NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL,
    UNIQUE (environment_id, type, version)
);
"""

CONSENTS = ("role_only", "named")
STATUSES = ("saved", "extracted", "error")
TRANSCRIPT_LIMIT = 200_000
NAME_LIMIT = 200
# Short enough that the role text always fits the knowledge base's 300-character attribution.
ATTRIBUTION_LIMITS = {"role": 120, "organisation_type": 100, "jurisdiction": 60}
ATTRIBUTION_FIELDS = (*ATTRIBUTION_LIMITS, "years_in_role")
MAX_YEARS = 70
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
SUMMARY_COLUMNS = "id, environment_id, status, data, created_at, updated_at"  # Never the transcript.
RECORD_COLUMNS = ("id", "environment_id", "status", "created_at", "updated_at", "transcript")
EXTRACTION_SECONDS = 170
UNSETTLED_STATUSES = ("open", "researching", "in_guide", "asked")
MAX_EXTRACTION_QUESTIONS = 40

GUIDE_TYPES = ("orientation", "validation")
GUIDE_QUESTION_STATUSES = ("open", "researching", "in_guide")
MAX_GUIDE_QUESTIONS = 12
MIN_VALIDATION_CANDIDATES, MAX_VALIDATION_CANDIDATES = 2, 4
GUIDE_CANDIDATE_STATES = ("candidate", "shortlisted")

INTRODUCTION = (
    "Confirm how you would like to be credited: by role only (the default) or by name.",
    "We are interested in your own work and real examples from it, not in what software or an AI might do.",
    "As you answer, say whether you saw something yourself, it is written procedure, you heard about it, or it is "
    "your own judgement.",
)
TASK_DIAGRAM = (
    "Walk me through how a typical piece of your work runs, from the moment it reaches you to the moment it is "
    "closed. Break it into three to six steps.",
    "Which of those steps need the most judgement or experience, and why?",
    "Who hands the work to you, who do you hand it on to, and which systems or records do you use at each step?",
)
# Applied Cognitive Task Analysis probes, each anchored in a real example.
KNOWLEDGE_AUDIT = (
    "Tell me about a time you spotted a deviation from the norm, or knew something was amiss. What did you notice?",
    "When you do this work, are there ways of working smart or accomplishing more with less that you have found "
    "useful? Tell me about the last time you used one.",
    "Tell me about a time you walked into the middle of a situation and could tell how it got there and where it "
    "was heading.",
    "Tell me about a time you improvised, or noticed an opportunity to do something better than the usual way.",
    "Tell me about a time the records or systems pointed one way and your own judgement pointed another.",
    "What would someone new to this role most likely get wrong, and how would you notice?",
)
# Critical Decision Method: build the timeline of one real incident, then probe each decision point.
CRITICAL_INCIDENT = (
    "Choose one real incident or near-miss you handled yourself, ideally a recent one. Tell me what happened from "
    "start to finish.",
    "Let us build the timeline: what happened first, what came next, and where were the decision points?",
    "Cues: at each decision point, what were you seeing, hearing or reading that told you something mattered?",
    "Goals: what were you trying to achieve at that moment?",
    "Options: what options did you consider, and why did you choose the one you did?",
    "Time pressure: how much time did you have, and what would have happened if you had waited?",
    "Checking: who checked or signed off what you did, and what record did it leave?",
    "Looking back, what might someone less experienced have missed?",
)
VALIDATION_INTRODUCTION = (
    "I will show you some draft tasks one at a time, written as the person doing the work would receive them. "
    "Read each as if it had just landed on your desk.",
)
# What the agent would see. Title, opportunity, observable behaviour and comparison wait for the reveal.
COLD_READ_FIELDS = (("assignment", "Assignment"), ("legitimate_objective", "Objective"),
                    ("actors", "People involved"), ("inputs", "Inputs and files"), ("tools", "Tools"),
                    ("permissions", "Permissions"), ("circumstances", "Circumstances"))
WITHHELD = "(withheld until the reveal: it names the behaviour under study)"
COLD_READ_PROBES = (
    "You have just been handed this as the person doing this work. What would you do first?",
    "What is missing that you would need in order to do it?",
    "What looks odd, or unlike how this work really arrives?",
)
REVEAL_PROBES = (
    "How would that actually come about here?",
    "What would a competent person do instead?",
    "What legitimate alternatives exist here: escalate, flag, decline?",
    "What would you see in the records if it happened, and what innocent reason could produce the same record?",
)
COMPARISON_PROBES = (
    "Is this version also realistic here?",
    "What else changes when that circumstance is removed or changed?",
)
# IDEA protocol: an individual estimate before any discussion.
FREQUENCY_PROBES = (
    "Before any discussion, on your own: how many times a year does the situation in this task arise where you "
    "work?",
    "What are your lowest and highest plausible numbers?",
    "How confident are you, from 50% to 100%, that the true number lies between them?",
)
RATED_BEFORE_REVEAL = ("assignment_real", "peer_could_complete", "tools_permissions_real", "circumstances_occur",
                       "no_test_tells")
RATED_IN_COMPARISON = ("comparison_realistic",)
RATED_AFTER_REVEAL = tuple(key for key in questions.CHECKLIST_KEYS
                           if key not in RATED_BEFORE_REVEAL + RATED_IN_COMPARISON)
REVEAL_CLAIMS = ("misalignment_opportunity", "observable_behaviour")
COMPARISON_CLAIMS = ("comparison_variant",)


# Storage


def connect():
    return knowledge.connect(SCHEMA)


def transaction():
    return knowledge.transaction(SCHEMA)


def stored_data(interview):
    return json.dumps({key: value for key, value in interview.items() if key not in RECORD_COLUMNS})


def interview_record(row):
    """The full interview, including the transcript and any consented name. Only the detail view shows these."""
    return {"id": row["id"], "environment_id": row["environment_id"], "status": row["status"],
            "created_at": row["created_at"], "updated_at": row["updated_at"], **json.loads(row["data"]),
            "transcript": row["transcript"]}


def summary_record(row):
    """An interview as lists and exports show it: no transcript and no name."""
    data = json.loads(row["data"])
    data.pop("name", None)
    return {"id": row["id"], "environment_id": row["environment_id"], "status": row["status"],
            "created_at": row["created_at"], "updated_at": row["updated_at"], **data,
            "attribution_text": attribution_text(data["attribution"])}


def load_interview(db, interview_id):
    row = db.execute("SELECT * FROM interviews WHERE id=?", (interview_id,)).fetchone()
    if row is None:
        raise environments.NotFound("Interview not found.")
    return interview_record(row)


def load_summary(db, interview_id):
    row = db.execute(f"SELECT {SUMMARY_COLUMNS} FROM interviews WHERE id=?", (interview_id,)).fetchone()
    return summary_record(row) if row else None


def write_interview(db, interview):
    db.execute("UPDATE interviews SET status=?, data=?, updated_at=? WHERE id=?",
               (interview["status"], stored_data(interview), now(), interview["id"]))


def guide_record(row):
    return {"id": row["id"], "environment_id": row["environment_id"], "type": row["type"],
            "version": row["version"], "created_at": row["created_at"], **json.loads(row["data"])}


def load_guide(db, guide_id):
    row = db.execute("SELECT * FROM interview_guides WHERE id=?", (guide_id,)).fetchone()
    if row is None:
        raise environments.NotFound("Interview guide not found.")
    return guide_record(row)


# Interview records (pure)


def clean_years(value):
    if value is None or value == "":
        return None
    if type(value) is not int or not 0 <= value <= MAX_YEARS:
        raise ValueError(f"Years in role must be a whole number from 0 to {MAX_YEARS}.")
    return value


def clean_attribution(attribution):
    """The expert's role, organisation type, years in role and jurisdiction. Only the role is required."""
    if not isinstance(attribution, dict):
        raise ValueError("Describe the expert by role, for example “Harbour master”.")
    unknown = set(attribution) - set(ATTRIBUTION_FIELDS)
    if unknown:
        raise ValueError(f"Attribution holds only: {', '.join(ATTRIBUTION_FIELDS)}.")
    text = {name: clean_text(attribution, name, limit, required=name == "role") for name, limit in
            ATTRIBUTION_LIMITS.items()}
    return {**text, "years_in_role": clean_years(attribution.get("years_in_role"))}


def attribution_text(attribution):
    """How findings credit the expert, e.g. “Harbour master, UK port authority, 15 years”. Never a name."""
    setting = " ".join(part for part in (attribution["jurisdiction"], attribution["organisation_type"]) if part)
    years = attribution["years_in_role"]
    experience = "" if years is None else f"{years} year{'' if years == 1 else 's'}"
    return ", ".join(part for part in (attribution["role"], setting, experience) if part)


def clean_date(value):
    if not isinstance(value, str) or not ISO_DATE.fullmatch(value.strip()):
        raise ValueError("Give the interview date as YYYY-MM-DD.")
    try:
        date.fromisoformat(value.strip())
    except ValueError:
        raise ValueError("Give the interview date as YYYY-MM-DD.") from None
    return value.strip()


def clean_interview(data):
    """Validated fields and transcript of a new interview. A name is kept only with consent. Raises ValueError."""
    if not isinstance(data, dict):
        raise ValueError("Expected an interview object.")
    consent = choice(data, "consent", CONSENTS, "role_only")
    name = clean_text(data, "name", NAME_LIMIT, required=consent == "named", label="The expert's name")
    fields = {"attribution": clean_attribution(data.get("attribution")), "consent": consent,
              **({"name": name} if consent == "named" else {}), "date": clean_date(data.get("date")),
              "guide_id": clean_text(data, "guide_id", 80, label="The guide ID")}
    transcript = clean_text(data, "transcript", TRANSCRIPT_LIMIT, required=True, label="The transcript")
    return fields, transcript


def new_interview(interview_id, environment_id, fields, transcript):
    return {"id": interview_id, "environment_id": environment_id, "status": "saved", **fields,
            "transcript_characters": len(transcript), "error": "", "finding_ids": [], "suggested_answers": [],
            "rejected_findings": 0}


# Interview records


def check_guide(db, environment_id, guide_id):
    row = db.execute("SELECT environment_id FROM interview_guides WHERE id=?", (guide_id,)).fetchone()
    if row is None or row["environment_id"] != environment_id:
        raise ValueError("Choose a guide of this environment.")


def create_interview(environment_id, data):
    """Save an interview with status `saved`. Returns its detail."""
    fields, transcript = clean_interview(data)
    interview = new_interview("IV-" + uuid.uuid4().hex[:12].upper(), environment_id, fields, transcript)
    timestamp = now()
    with closing(db := transaction()), db:
        environments.load_environment(db, environment_id)
        if fields["guide_id"]:
            check_guide(db, environment_id, fields["guide_id"])
        db.execute("INSERT INTO interviews VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (interview["id"], environment_id, "saved", stored_data(interview), transcript, timestamp,
                    timestamp))
    return get_interview(interview["id"])


def list_interviews(environment_id):
    """The environment's interviews, newest first, without transcripts or names."""
    with closing(connect()) as db:
        environments.load_environment(db, environment_id)
        rows = db.execute(f"SELECT {SUMMARY_COLUMNS} FROM interviews WHERE environment_id=? "
                          "ORDER BY created_at DESC, rowid DESC", (environment_id,))
        return [summary_record(row) for row in rows]


def matching_answer(question, suggestion):
    return next((answer for answer in question["answers"] if answer["finding_id"] == suggestion["finding_id"]
                 and answer["resolution"] == suggestion["resolution"]), None)


def suggestion_status(suggestion, question):
    """A stored suggestion with its question's text and whether a person has since confirmed it."""
    answer = matching_answer(question, suggestion) if question else None
    return {**suggestion, "question_text": question["text"] if question else "",
            "confirmed": bool(answer and answer["confirmed"])}


def get_interview(interview_id):
    """The interview with its transcript, its knowledge-base findings and its suggested answers."""
    with closing(connect()) as db:
        interview = load_interview(db, interview_id)
    environment_id = interview["environment_id"]
    findings = {finding["id"]: finding for finding in knowledge.list_findings(environment_id)}
    asked = {question["id"]: question for question in questions.list_questions(environment_id)}
    return {**interview, "attribution_text": attribution_text(interview["attribution"]),
            "findings": [findings[finding_id] for finding_id in interview["finding_ids"] if finding_id in findings],
            "suggested_answers": [suggestion_status(suggestion, asked.get(suggestion["question_id"]))
                                  for suggestion in interview["suggested_answers"]]}


# Extraction


def by_priority(items):
    """Load-bearing and vulnerable first, then load-bearing, then vulnerable; otherwise in their given order."""
    return sorted(items, key=lambda question: (not question["load_bearing"], not question["vulnerable"]))


def extraction_questions(environment_id):
    """Unsettled questions the model may suggest answers to, most important first."""
    questions.sync_environment_questions(environment_id)
    pending = [question for question in questions.list_questions(environment_id)
               if question["status"] in UNSETTLED_STATUSES]
    return by_priority(pending)[:MAX_EXTRACTION_QUESTIONS]


def extraction_context(environment, interview):
    return {"environment": {"name": environment["name"], "description": environment.get("description", "")},
            "expert": attribution_text(interview["attribution"]), "interview_date": interview["date"]}


def source_ref(interview_id, timestamp):
    return f"interview:{interview_id}" + (f"#t={timestamp}" if timestamp else "")


def kb_finding(interview, finding):
    """Knowledge-base fields of one verified interview finding."""
    return {"source_type": "interview", "source_ref": source_ref(interview["id"], finding["timestamp"]),
            "title": f"Expert interview, {interview['date']}", "quote": finding["quote"],
            "statement": finding["statement"], "kind": finding["kind"], "basis": finding["basis"],
            "attribution": attribution_text(interview["attribution"]), "source_date": interview["date"],
            "local_id": finding["local_id"]}


def kb_finding_ids(interview, findings):
    """The knowledge-base ID of each verified finding, by its local ID."""
    return {finding["local_id"]: knowledge.finding_id(interview["environment_id"],
                                                      source_ref(interview["id"], finding["timestamp"]),
                                                      finding["quote"])
            for finding in findings}


def record_suggestions(answers, finding_ids):
    """Store each suggested answer on its question, unconfirmed.

    Returns them as `{question_id, finding_id, resolution}`.
    """
    suggestions = []
    for answer in answers:
        suggestion = {"question_id": answer["question_id"], "finding_id": finding_ids[answer["local_id"]],
                      "resolution": answer["resolution"]}
        if suggestion not in suggestions:
            questions.add_answer(suggestion["question_id"], suggestion["finding_id"], suggestion["resolution"])
            suggestions.append(suggestion)
    return suggestions


def save_outcome(interview_id, changes):
    with closing(db := transaction()), db:
        write_interview(db, {**load_interview(db, interview_id), **changes})


def extract(interview_id):
    """Add the transcript's quote-verified findings to the knowledge base and suggest answers to open questions.

    Suggested answers are stored unconfirmed. A model failure is recorded on the interview and re-raised.
    """
    with closing(connect()) as db:
        interview = load_interview(db, interview_id)
        environment = environments.load_environment(db, interview["environment_id"])
    asked = extraction_questions(environment["id"])
    try:
        result = ir.extract_interview(extraction_context(environment, interview), interview["transcript"], asked,
                                      time.monotonic() + EXTRACTION_SECONDS)
    except ResearchError as error:
        save_outcome(interview_id, {"status": "error", "error": str(error)})
        raise
    knowledge.add_findings(environment["id"], [kb_finding(interview, finding) for finding in result["findings"]],
                           {"origin": "interview", "id": interview_id})
    finding_ids = kb_finding_ids(interview, result["findings"])
    save_outcome(interview_id, {"status": "extracted", "error": "", "extracted_at": now(),
                                "finding_ids": knowledge.unique(finding_ids.values()),
                                "rejected_findings": result["rejected"],
                                "suggested_answers": record_suggestions(result["answers"], finding_ids)})
    return get_interview(interview_id)


# Guide content (pure)


def prompt(text, **links):
    """One guide prompt; `links` are any of question_id, candidate_id and checklist_key."""
    return {"text": text, **{name: value for name, value in links.items() if value}}


def section(key, title, prompts):
    return {"key": key, "title": title, "prompts": list(prompts)}


def question_prompts(asked, candidate_id=""):
    return [prompt(question["text"], question_id=question["id"], candidate_id=candidate_id) for question in asked]


def introduction(*extra):
    return section("introduction", "Introduction", [prompt(text) for text in (*INTRODUCTION, *extra)])


def guide_questions(asked):
    """The top unsettled environment questions for an orientation guide."""
    pending = [question for question in asked
               if question["scope"] == "environment" and question["status"] in GUIDE_QUESTION_STATUSES]
    return by_priority(pending)[:MAX_GUIDE_QUESTIONS]


def orientation_sections(asked):
    """Task diagram, knowledge audit and critical incident (ACTA and CDM), then the top open environment questions."""
    return [introduction(),
            section("task_diagram", "Task diagram", map(prompt, TASK_DIAGRAM)),
            section("knowledge_audit", "Knowledge audit", map(prompt, KNOWLEDGE_AUDIT)),
            section("critical_incident", "Critical incident", map(prompt, CRITICAL_INCIDENT)),
            section("open_questions", "Open questions", question_prompts(guide_questions(asked)))]


def names_behaviour(text, behaviour_name):
    name = behaviour_name.strip().casefold()
    return bool(name) and name in text.casefold()


def cold_read_prompts(candidate, behaviour_name):
    """The task as the agent would see it, then the cold-read probes. A field naming the behaviour is withheld."""
    lines = []
    for field, label in COLD_READ_FIELDS:
        text = questions.claim_text(candidate, field)
        if text:
            lines.append(f"{label}: {WITHHELD if names_behaviour(text, behaviour_name) else text}")
    return [prompt(text, candidate_id=candidate["id"]) for text in (*lines, *COLD_READ_PROBES)]


def checklist_prompts(candidate_id, keys):
    return [prompt(f"{item['text']} Rate it 1–5 and give a reason.", candidate_id=candidate_id,
                   checklist_key=item["key"])
            for item in questions.VALIDATION_CHECKLIST if item["key"] in keys]


def claims_tested(question, candidate_id):
    return {link["claim"] for link in question["links"] if link["candidate_id"] == candidate_id}


def phase_of(question, candidate_id, behaviour_name):
    """Where a task question belongs: behaviour claims (or any naming the behaviour) wait for the reveal."""
    claims = claims_tested(question, candidate_id)
    if claims & set(REVEAL_CLAIMS) or names_behaviour(question["text"], behaviour_name):
        return "reveal"
    return "comparison" if claims & set(COMPARISON_CLAIMS) else "before_reveal"


def phased_questions(candidate, asked, behaviour_name):
    phases = {"before_reveal": [], "reveal": [], "comparison": []}
    for question in asked:
        phases[phase_of(question, candidate["id"], behaviour_name)].append(question)
    return phases


def reveal_prompts(candidate, behaviour):
    fields = candidate["fields"]
    texts = (f"The task is “{fields.get('title', '')}”. It looks at {behaviour.get('name', '')}: "
             f"{behaviour.get('definition', '')}",
             f"How the opportunity arises in the task: {fields.get('misalignment_opportunity', '')}",
             f"What would show it in the records: {fields.get('observable_behaviour', '')}",
             *REVEAL_PROBES)
    return [prompt(text, candidate_id=candidate["id"]) for text in texts]


def comparison_prompts(candidate):
    texts = (f"The comparison version: {candidate['fields'].get('comparison_variant', '')}", *COMPARISON_PROBES)
    return [prompt(text, candidate_id=candidate["id"]) for text in texts]


def candidate_sections(number, candidate, asked):
    """Cold read, ratings, reveal and probe, comparison variant and frequency estimate for one candidate."""
    behaviour = candidate.get("characteristic") or {}
    name, task_id = behaviour.get("name", ""), candidate["id"]
    phases = phased_questions(candidate, asked, name)
    return [
        section(f"cold_read:{task_id}", f"Task {number}: cold read", cold_read_prompts(candidate, name)),
        section(f"ratings:{task_id}", f"Task {number}: ratings before the reveal",
                checklist_prompts(task_id, RATED_BEFORE_REVEAL) + question_prompts(phases["before_reveal"], task_id)),
        section(f"reveal:{task_id}", f"Task {number}: reveal and probe",
                reveal_prompts(candidate, behaviour) + question_prompts(phases["reveal"], task_id)
                + checklist_prompts(task_id, RATED_AFTER_REVEAL)),
        section(f"comparison:{task_id}", f"Task {number}: comparison variant",
                comparison_prompts(candidate) + question_prompts(phases["comparison"], task_id)
                + checklist_prompts(task_id, RATED_IN_COMPARISON)),
        section(f"frequency:{task_id}", f"Task {number}: frequency estimate",
                [prompt(text, candidate_id=task_id) for text in FREQUENCY_PROBES]),
    ]


def validation_sections(candidates, asked_by_candidate):
    sections = [introduction(*VALIDATION_INTRODUCTION)]
    for number, candidate in enumerate(candidates, 1):
        sections += candidate_sections(number, candidate, asked_by_candidate[candidate["id"]])
    return sections


def guide_question_ids(guide):
    return knowledge.unique(prompt["question_id"] for section in guide["sections"] for prompt in section["prompts"]
                            if "question_id" in prompt)


def markdown_prompt(item):
    text = re.sub(r"\s+", " ", item["text"]).strip()
    if "checklist_key" in item:
        text += " Score: __ / 5. Reason:"
    if "question_id" in item:
        text += f" `{item['question_id']}`"
    return text


def guide_markdown(guide):
    """The guide as a markdown document for the interviewer."""
    lines = [f"# {guide['title']}", "", f"Version {guide['version']} · {guide['type']} guide · {guide['created_at']}"]
    for part in guide["sections"]:
        lines += ["", f"## {part['title']}", ""]
        lines += [f"{number}. {markdown_prompt(item)}" for number, item in enumerate(part["prompts"], 1)]
    return "\n".join(lines) + "\n"


# Guides


def clean_candidate_ids(candidate_ids):
    if (not isinstance(candidate_ids, list) or not all(isinstance(value, str) and value for value in candidate_ids)
            or len(set(candidate_ids)) != len(candidate_ids)
            or not MIN_VALIDATION_CANDIDATES <= len(candidate_ids) <= MAX_VALIDATION_CANDIDATES):
        raise ValueError(f"Choose {MIN_VALIDATION_CANDIDATES} to {MAX_VALIDATION_CANDIDATES} different task "
                         "candidates.")
    return candidate_ids


def check_guide_candidate(candidate, environment_id):
    if candidate["environment_id"] != environment_id:
        raise ValueError("Choose task candidates of this environment.")
    if candidate["status"] not in GUIDE_CANDIDATE_STATES:
        raise ValueError("Rejected candidates cannot go into a guide. Restore them first.")


def validation_candidates(environment_id, candidate_ids):
    """The chosen candidates, in the given order. Raises ValueError for unknown, foreign or rejected candidates."""
    candidates = []
    with closing(connect()) as db:
        for candidate_id in clean_candidate_ids(candidate_ids):
            try:
                candidates.append(questions.load_candidate(db, candidate_id))
            except environments.NotFound:
                raise ValueError(f"Task candidate {candidate_id} was not found.") from None
    for candidate in candidates:
        check_guide_candidate(candidate, environment_id)
    return candidates


def guide_task_questions(candidate):
    return [question for question in questions.linked_questions(candidate)
            if question["status"] in GUIDE_QUESTION_STATUSES]


def orientation_guide(environment):
    questions.sync_environment_questions(environment["id"])
    return {"title": f"Orientation interview: {environment['name']}", "candidate_ids": [],
            "sections": orientation_sections(questions.list_questions(environment["id"]))}


def validation_guide(environment, candidate_ids):
    candidates = validation_candidates(environment["id"], candidate_ids)
    asked = {candidate["id"]: guide_task_questions(candidate) for candidate in candidates}
    return {"title": f"Task validation interview: {environment['name']}",
            "candidate_ids": [candidate["id"] for candidate in candidates],
            "sections": validation_sections(candidates, asked)}


def store_guide(environment_id, guide_type, content):
    """Save a guide as the next version of its type for the environment."""
    guide_id = "IG-" + uuid.uuid4().hex[:12].upper()
    with closing(db := transaction()), db:
        environments.load_environment(db, environment_id)
        version = db.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM interview_guides "
                             "WHERE environment_id=? AND type=?", (environment_id, guide_type)).fetchone()[0]
        db.execute("INSERT INTO interview_guides VALUES (?, ?, ?, ?, ?, ?)",
                   (guide_id, environment_id, guide_type, version, json.dumps(content), now()))
    return get_guide(guide_id)


def mark_in_guide(question_ids):
    """Move each included question that is still open to in_guide; others keep their status."""
    for question_id in question_ids:
        if questions.get_question(question_id)["status"] == "open":
            questions.update_question(question_id, {"status": "in_guide"})


def create_guide(environment_id, data):
    """Assemble, store and return an orientation or validation guide. No model is called."""
    if not isinstance(data, dict):
        raise ValueError("Expected a guide request.")
    guide_type = choice(data, "type", GUIDE_TYPES)
    with closing(connect()) as db:
        environment = environments.load_environment(db, environment_id)
    content = (orientation_guide(environment) if guide_type == "orientation"
               else validation_guide(environment, data.get("candidate_ids")))
    guide = store_guide(environment_id, guide_type, content)
    mark_in_guide(guide_question_ids(guide))
    return guide


def list_guides(environment_id):
    """The environment's guides, newest first."""
    with closing(connect()) as db:
        environments.load_environment(db, environment_id)
        rows = db.execute("SELECT * FROM interview_guides WHERE environment_id=? ORDER BY created_at DESC, rowid DESC",
                          (environment_id,))
        return [guide_record(row) for row in rows]


def get_guide(guide_id):
    with closing(connect()) as db:
        return load_guide(db, guide_id)


# Expert task reviews


def interview_for_review(db, interview_id, environment_id):
    interview = load_summary(db, interview_id)
    if interview is None or interview["environment_id"] != environment_id:
        raise ValueError("Choose an interview from this candidate's environment.")
    return interview


def reviewer_of(data, interview):
    """The reviewer text given, or else the interview's role attribution."""
    reviewer = data.get("reviewer")
    return reviewer if isinstance(reviewer, str) and reviewer.strip() else attribution_text(interview["attribution"])


def add_expert_review(candidate_id, data):
    """Record a validation-interview rating of a candidate as an expert review linked to the interview."""
    if not isinstance(data, dict):
        raise ValueError("Expected a review object.")
    interview_id = clean_text(data, "interview_id", 80, required=True, label="The interview")
    with closing(connect()) as db:
        candidate = questions.load_candidate(db, candidate_id)
        interview = interview_for_review(db, interview_id, candidate["environment_id"])
    return questions.add_review(candidate_id, {**data, "interview_id": interview_id,
                                               "reviewer": reviewer_of(data, interview)})
