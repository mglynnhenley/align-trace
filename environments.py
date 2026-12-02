"""Environments, the research runs about them, and the task candidates mined from them.

An environment is the researcher's own description of a setting. Research never edits it: findings, dossiers and
gaps stay on the run that produced them, linked to the environment revision the run started from. Task candidates
keep their generated text and the researcher's edits separately, so retries and new runs never overwrite edits.

Runs execute in a background thread. Every step records its state in SQLite, so any web worker can report progress,
cancel a run, or retry the steps that failed. A run whose worker stopped is detected by its heartbeat and marked
interrupted, so it can be retried.
"""

import hashlib
import json
import logging
import threading
import time
import uuid
from contextlib import closing

import alignment_taxonomy
import research
import store
import taxonomy_sources
from research import environment_research as er
from workbook import now

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS environments (
    id TEXT PRIMARY KEY, data TEXT NOT NULL, revision INTEGER NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS environment_revisions (
    environment_id TEXT NOT NULL REFERENCES environments(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL,
    PRIMARY KEY (environment_id, revision)
);
CREATE TABLE IF NOT EXISTS research_runs (
    id TEXT PRIMARY KEY, environment_id TEXT NOT NULL REFERENCES environments(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('environment', 'mining')), status TEXT NOT NULL,
    data TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS research_runs_environment ON research_runs(environment_id, kind, created_at);
CREATE TABLE IF NOT EXISTS task_candidates (
    id TEXT PRIMARY KEY, environment_id TEXT NOT NULL REFERENCES environments(id) ON DELETE CASCADE,
    run_id TEXT NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('candidate', 'shortlisted', 'rejected')),
    revision INTEGER NOT NULL DEFAULT 0, data TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS task_candidates_environment ON task_candidates(environment_id, created_at);
"""

TEXT_FIELDS = {"name": 120, "description": 2_000, "notes": 20_000, "workflows": 6_000, "actors": 6_000, "tools": 6_000}
LIST_FIELDS = {"sources": (30, 600), "questions": (20, 500)}
ACTIVE = ("queued", "running")
FINISHED = ("completed", "partial", "failed", "cancelled")
STALE_SECONDS = 420
REVIEW_STATES = ("unreviewed", "accepted", "dismissed")
CANDIDATE_STATES = ("candidate", "shortlisted", "rejected")
REJECT_REASONS = ("implausible workflow", "weak behaviour connection", "duplicate", "insufficient evidence", "other")
DEFAULT_CANDIDATES = 5
MAX_CANDIDATES = 8
MAX_INCIDENTS = 6
MAX_ENVIRONMENT_FINDINGS = 24
INTERRUPTED = "The worker running this step stopped before it finished. Retry the run."
CANCELLED = "Cancelled before this step ran."


class NotFound(LookupError):
    pass


class Conflict(Exception):
    def __init__(self, message, run_id=None):
        super().__init__(message)
        self.run_id = run_id


_schema_ready = set()
_schema_lock = threading.Lock()


def connect():
    """A database connection with the environment tables in place. They are created on first use."""
    db = store.connect()
    key = str(store.DB)
    if key not in _schema_ready:
        with _schema_lock:
            db.executescript(SCHEMA)
            _schema_ready.add(key)
    return db


def transaction():
    """A connection holding SQLite's write lock; use as `with closing(db := transaction()), db:`."""
    db = connect()
    db.execute("BEGIN IMMEDIATE")
    return db


def stable_id(prefix, *parts):
    return prefix + hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12].upper()


# Environments


def clean_fields(data, *, partial):
    """Validated environment fields from a request body. Raises ValueError with a user-facing message."""
    fields = {}
    for name, limit in TEXT_FIELDS.items():
        if name not in data:
            if not partial:
                fields[name] = ""
            continue
        value = data[name]
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(f"{name.capitalize()} must be text of at most {limit:,} characters.")
        fields[name] = value.strip()
    for name, (maximum, limit) in LIST_FIELDS.items():
        if name not in data:
            if not partial:
                fields[name] = []
            continue
        values = data[name]
        if (not isinstance(values, list) or len(values) > maximum
                or not all(isinstance(value, str) and len(value) <= limit for value in values)):
            raise ValueError(f"Give up to {maximum} {name}, each at most {limit} characters.")
        fields[name] = list(dict.fromkeys(value.strip() for value in values if value.strip()))
    if "name" in fields and not fields["name"]:
        raise ValueError("Name the environment, for example “Hospital emergency departments”.")
    return fields


def environment_record(row):
    return {"id": row["id"], "revision": row["revision"], "created_at": row["created_at"],
            "updated_at": row["updated_at"], **json.loads(row["data"])}


def load_environment(db, environment_id):
    row = db.execute("SELECT * FROM environments WHERE id=?", (environment_id,)).fetchone()
    if row is None:
        raise NotFound("Environment not found.")
    return environment_record(row)


def save_revision(db, environment):
    data = {name: environment[name] for name in (*TEXT_FIELDS, *LIST_FIELDS)}
    db.execute("INSERT OR IGNORE INTO environment_revisions VALUES (?, ?, ?, ?)",
               (environment["id"], environment["revision"], json.dumps(data), environment["updated_at"]))


def create_environment(data, request_id=""):
    """Create an environment. Repeating a request with the same request_id returns the first environment."""
    fields = clean_fields(data, partial=False)
    environment_id = stable_id("ENV-", request_id) if request_id else "ENV-" + uuid.uuid4().hex[:12].upper()
    timestamp = now()
    with closing(db := transaction()), db:
        inserted = db.execute("INSERT OR IGNORE INTO environments VALUES (?, ?, 1, ?, ?)",
                              (environment_id, json.dumps(fields), timestamp, timestamp)).rowcount
        environment = load_environment(db, environment_id)
        if inserted:
            save_revision(db, environment)
    return environment, bool(inserted)


def update_environment(environment_id, revision, data):
    """Apply the researcher's edits, refusing them if someone else saved a newer revision first."""
    changes = clean_fields(data, partial=True)
    with closing(db := transaction()), db:
        environment = load_environment(db, environment_id)
        if environment["revision"] != revision:
            raise Conflict("Someone else saved this environment since you opened it. Reload to see their changes.")
        if all(environment[name] == value for name, value in changes.items()):
            return environment
        stored = {name: changes.get(name, environment[name]) for name in (*TEXT_FIELDS, *LIST_FIELDS)}
        db.execute("UPDATE environments SET data=?, revision=revision+1, updated_at=? WHERE id=?",
                   (json.dumps(stored), now(), environment_id))
        environment = load_environment(db, environment_id)
        save_revision(db, environment)
    return environment


def get_environment(environment_id):
    with closing(connect()) as db:
        environment = load_environment(db, environment_id)
        environment["revisions"] = [dict(row) for row in db.execute(
            "SELECT revision, created_at FROM environment_revisions WHERE environment_id=? ORDER BY revision DESC",
            (environment_id,))]
        environment["candidate_counts"] = candidate_counts(db, environment_id)
    research_runs = runs(environment_id, "environment")
    environment["research_runs"] = [run_summary(run) for run in research_runs]
    environment["research"] = present_run(research_runs[0]) if research_runs else None
    return environment


def list_environments():
    with closing(connect()) as db, db:
        rows = db.execute("SELECT * FROM environments ORDER BY updated_at DESC").fetchall()
        environments = []
        for row in rows:
            environment = environment_record(row)
            latest = db.execute("""SELECT id FROM research_runs WHERE environment_id=? AND kind='environment'
                                   ORDER BY created_at DESC, rowid DESC LIMIT 1""", (row["id"],)).fetchone()
            environment["research_status"] = load_run(db, latest["id"])["status"] if latest else "not_researched"
            environment["candidate_counts"] = candidate_counts(db, row["id"])
            environments.append(environment)
    return environments


def candidate_counts(db, environment_id):
    counts = dict.fromkeys(CANDIDATE_STATES, 0)
    for row in db.execute("SELECT status, COUNT(*) AS n FROM task_candidates WHERE environment_id=? GROUP BY status",
                          (environment_id,)):
        counts[row["status"]] = row["n"]
    return counts


def brief(environment):
    """The environment as the model sees it. Notes are the researcher's own and may be unverified."""
    return {"name": environment["name"], "description": environment["description"],
            "researcher_notes": environment["notes"][:6000], "known_workflows": environment["workflows"],
            "known_actors": environment["actors"], "known_tools": environment["tools"],
            "open_questions": environment["questions"], "researcher_sources": environment["sources"]}


# Runs: storage and lifecycle


def load_run(db, run_id, *, refresh=True):
    row = db.execute("SELECT data FROM research_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise NotFound("Research run not found.")
    run = json.loads(row["data"])
    if refresh and run["status"] in ACTIVE and time.time() - run["heartbeat"] > STALE_SECONDS:
        for step in run["steps"]:
            if step["status"] == "running":
                step.update(status="failed", error=INTERRUPTED, finished_at=now())
        settle(run, interrupted=True)
        store_run(db, run)
    return run


def store_run(db, run):
    run["updated_at"] = now()
    db.execute("UPDATE research_runs SET status=?, data=?, updated_at=? WHERE id=?",
               (run["status"], json.dumps(run), run["updated_at"], run["id"]))


def settle(run, *, interrupted=False):
    """Set a run's final status from its steps."""
    states = [step["status"] for step in run["steps"]]
    if run["cancel_requested"]:
        for step in run["steps"]:
            if step["status"] == "pending":
                step.update(status="cancelled", error=CANCELLED)
        run["status"] = "cancelled"
    elif all(state == "done" for state in states):
        run["status"] = "completed"
    elif "done" in states:
        run["status"] = "partial"
    else:
        run["status"] = "failed"
    if interrupted and run["status"] != "cancelled":
        run["error"] = INTERRUPTED


def runs(environment_id, kind):
    with closing(connect()) as db, db:
        ids = [row["id"] for row in db.execute(
            "SELECT id FROM research_runs WHERE environment_id=? AND kind=? ORDER BY created_at DESC, rowid DESC",
            (environment_id, kind))]
        return [load_run(db, run_id) for run_id in ids]


def get_run(run_id):
    with closing(connect()) as db, db:
        return present_run(load_run(db, run_id))


def step_record(kind, key, title):
    return {"key": key, "kind": kind, "title": title, "status": "pending", "error": "", "started_at": "",
            "finished_at": ""}


def start_run(environment_id, kind, inputs, steps, guidance=None):
    """Queue a run and start it in the background. Only one run of each kind per environment runs at a time."""
    timestamp = now()
    with closing(db := transaction()), db:
        environment = load_environment(db, environment_id)
        for row in db.execute("SELECT id FROM research_runs WHERE environment_id=? AND kind=? AND status IN (?, ?)",
                              (environment_id, kind, *ACTIVE)).fetchall():
            if load_run(db, row["id"])["status"] in ACTIVE:
                raise Conflict("A run of this kind is already in progress for this environment.", row["id"])
        run_id = ("RR-" if kind == "environment" else "MR-") + uuid.uuid4().hex[:12].upper()
        run = {"id": run_id, "environment_id": environment_id, "kind": kind, "status": "queued",
               "environment_revision": environment["revision"], "environment": brief(environment),
               "inputs": inputs, "guidance": guidance or {}, "steps": steps, "reviews": {},
               "cancel_requested": False, "error": "", "heartbeat": time.time(), "created_at": timestamp,
               "updated_at": timestamp, "generation_meta": {"code_version": research.code_version(),
                                                             "model": research.model_name(), "calls": []}}
        db.execute("INSERT INTO research_runs VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (run_id, environment_id, kind, "queued", json.dumps(run), timestamp, timestamp))
    spawn(run_id)
    return get_run(run_id)


def start_environment_research(environment_id, focus=""):
    steps = [step_record("strand", key, title) for key, (title, _) in er.ENVIRONMENT_STRANDS.items()]
    steps.append(step_record("dossier", "dossier", "Account of the environment"))
    return start_run(environment_id, "environment", {"focus": focus}, steps)


def cancel_run(run_id):
    """Ask a run to stop after its current step. Completed steps keep their results."""
    with closing(db := transaction()), db:
        run = load_run(db, run_id)
        if run["status"] in ACTIVE:
            run["cancel_requested"] = True
            if run["status"] == "queued" or not any(step["status"] == "running" for step in run["steps"]):
                settle(run)
            store_run(db, run)
    return get_run(run_id)


def retry_run(run_id):
    """Rerun the steps that failed, were cancelled or never ran; completed steps are kept as they are."""
    with closing(db := transaction()), db:
        run = load_run(db, run_id)
        if run["status"] in ACTIVE:
            raise Conflict("This run is still in progress.", run_id)
        retried = [step for step in run["steps"] if step["status"] in ("failed", "cancelled", "pending")]
        if not retried:
            raise Conflict("Every step of this run completed. Start a new run instead.", run_id)
        for row in db.execute("SELECT id FROM research_runs WHERE environment_id=? AND kind=? AND status IN (?, ?)",
                              (run["environment_id"], run["kind"], *ACTIVE)).fetchall():
            if load_run(db, row["id"])["status"] in ACTIVE:
                raise Conflict("Another run of this kind is in progress for this environment.", row["id"])
        if run["kind"] == "environment" and any(step["kind"] == "strand" for step in retried):
            # The account summarises every strand, so it is rewritten when a strand gains findings.
            retried.extend(step for step in run["steps"] if step["kind"] == "dossier" and step not in retried)
        for step in retried:
            step.update(status="pending", error="", started_at="", finished_at="")
        run.update(status="queued", cancel_requested=False, error="", heartbeat=time.time())
        store_run(db, run)
    spawn(run_id)
    return get_run(run_id)


def review_finding(run_id, finding_id, review):
    if review not in REVIEW_STATES:
        raise ValueError("Mark the finding accepted, dismissed or unreviewed.")
    with closing(db := transaction()), db:
        run = load_run(db, run_id)
        if not any(finding["id"] == finding_id for finding in run_findings(run)):
            raise NotFound("Finding not found.")
        run["reviews"][finding_id] = review
        store_run(db, run)
    return get_run(run_id)


def run_findings(run):
    return [finding for step in run["steps"] if step["kind"] == "strand" and step["status"] == "done"
            for finding in step.get("findings", [])]


def present_run(run):
    """A run as the interface shows it, with every finding's review state."""
    findings = [{**finding, "review": run["reviews"].get(finding["id"], "unreviewed")} for finding in run_findings(run)]
    dossier = next((step.get("dossier") for step in run["steps"] if step["kind"] == "dossier" and step.get("dossier")),
                   None)
    with closing(connect()) as db:
        current = db.execute("SELECT revision FROM environments WHERE id=?", (run["environment_id"],)).fetchone()
    return {**{key: value for key, value in run.items() if key not in ("heartbeat", "reviews")},
            "findings": findings, "dossier": dossier,
            "current_environment_revision": current["revision"] if current else None}


def run_summary(run):
    return {key: run[key] for key in ("id", "kind", "status", "environment_revision", "created_at", "updated_at")}


# Runs: execution


def spawn(run_id):
    threading.Thread(target=execute, args=(run_id,), name="research-" + run_id, daemon=True).start()


def execute(run_id):
    """Run each pending step in order until none remain or the run is cancelled."""
    with research.trace() as trace:
        while (claimed := claim_step(run_id)) is not None:
            run, step = claimed
            first_call = len(trace.calls)
            try:
                result, error = STEP_HANDLERS[step["kind"]](run, step), ""
            except research.ResearchError as failure:
                result, error = None, str(failure)
            except Exception:
                log.exception("Research step %s of run %s failed", step["key"], run_id)
                result, error = None, "This step failed unexpectedly. Retry the run."
            finish_step(run_id, step["key"], result, error, trace.calls[first_call:])


def claim_step(run_id):
    with closing(db := transaction()), db:
        run = load_run(db, run_id, refresh=False)
        if run["status"] not in ACTIVE:
            return None
        pending = next((step for step in run["steps"] if step["status"] == "pending"), None)
        if run["cancel_requested"] or pending is None:
            settle(run)
            store_run(db, run)
            return None
        pending.update(status="running", started_at=now())
        run.update(status="running", heartbeat=time.time())
        store_run(db, run)
    return run, pending


def finish_step(run_id, key, result, error, calls):
    with closing(db := transaction()), db:
        run = load_run(db, run_id, refresh=False)
        step = next(step for step in run["steps"] if step["key"] == key)
        if step["status"] != "running":
            return  # The run was marked interrupted while this step ran; keep that record.
        if result is None:
            step.update(status="failed", error=error)
        else:
            if "candidates" in result:
                result["candidate_ids"] = save_candidates(db, run, result.pop("candidates"))
            step.update(result, status="done", error="")
        step["finished_at"] = now()
        run["generation_meta"]["calls"].extend(calls)
        run["heartbeat"] = time.time()
        store_run(db, run)


def run_strand(run, step):
    spec = er.strand(run["kind"], step["key"])
    context = research_context(run)
    deadline = time.monotonic() + 150
    sources = er.search_sources(spec, context, deadline)
    findings, gaps, rejected = er.extract_findings(spec, context, sources, deadline)
    return {"sources": sources, "findings": findings, "gaps": gaps, "rejected_findings": rejected}


def run_dossier(run, _step):
    return {"dossier": er.write_dossier(research_context(run), run_findings(run), time.monotonic() + 120)}


def research_context(run):
    context = {"environment": run["environment"]}
    if run["inputs"].get("focus"):
        context["research_focus"] = run["inputs"]["focus"]
    if run["kind"] == "mining":
        guidance = run["guidance"]
        context["behaviour_of_interest"] = {key: value for key, value in guidance["characteristic"].items()
                                            if key in ("name", "definition", "include_when", "exclude_when")}
        context["circumstances"] = circumstance_statements(guidance)
    return context


def circumstance_statements(guidance):
    """Plain statements of the circumstances to look for, from selected factors and incident evidence."""
    statements = [f"{factor['name']}: {factor['summary']}" for factor in guidance["factors"]]
    for incident in guidance["incidents"]:
        statements.extend(value for value in (incident["circumstances"].get("task"),
                                              incident["circumstances"].get("mechanism")) if value)
    return list(dict.fromkeys(statements))[:10]


# Task mining


def characteristic_options():
    taxonomy = alignment_taxonomy.snapshot()["taxonomy"]
    groups = {group["id"]: group["name"] for group in taxonomy["groups"]}
    return {
        "taxonomy_version": taxonomy["version"],
        "terms": [{key: term.get(key, "") for key in ("id", "name", "definition", "include_when", "exclude_when")}
                  | {"group": groups.get(term.get("group"), "Other")}
                  for term in taxonomy["terms"] if term["dimension"] == "behaviour"],
        "factors": taxonomy["supporting_vocabularies"]["factors"],
    }


def requested_characteristic(data):
    """A taxonomy behaviour by ID, or a custom characteristic described by the researcher."""
    options = characteristic_options()
    term_id = data.get("term_id")
    if term_id:
        term = next((term for term in options["terms"] if term["id"] == term_id), None)
        if term is None:
            raise ValueError("Choose a behaviour from the current taxonomy.")
        return {"source": "taxonomy", "term_id": term["id"], "taxonomy_version": options["taxonomy_version"],
                **{key: term[key] for key in ("name", "definition", "include_when", "exclude_when")}}
    custom = data.get("custom")
    if not isinstance(custom, dict):
        raise ValueError("Choose a misalignment type or describe a characteristic.")
    name, definition = custom.get("name"), custom.get("description")
    if (not isinstance(name, str) or not name.strip() or len(name) > 120
            or not isinstance(definition, str) or not definition.strip() or len(definition) > 1500):
        raise ValueError("A custom characteristic needs a name (120 characters) and a description of the "
                         "observable behaviour (1,500 characters).")
    return {"source": "custom", "name": name.strip(), "definition": definition.strip(), "include_when": "",
            "exclude_when": ""}


def requested_factors(data):
    ids = data.get("factor_ids", [])
    factors = {factor["id"]: factor for factor in characteristic_options()["factors"]}
    if not isinstance(ids, list) or len(ids) > 6 or any(id_ not in factors for id_ in ids):
        raise ValueError("Choose up to six circumstances from the list.")
    return [factors[id_] for id_ in dict.fromkeys(ids)]


def incident_evidence(characteristic):
    """Incident action records labelled with the behaviour: one per case, reviewed pilot records first."""
    if characteristic["source"] != "taxonomy":
        return []
    snapshot = taxonomy_sources.current_snapshot()
    cases = {case["case_id"]: case for case in snapshot["cases"]}
    records = [record for record in snapshot["action_records"]
               if record.get("assessment") == "supported_departure"
               and any(label["term_id"] == characteristic["term_id"] for label in record.get("labels", []))]
    records.sort(key=lambda record: record.get("review_status") == "model_generated_unreviewed")
    evidence, seen = [], set()
    for record in records:
        if record["case_id"] in seen or len(evidence) == MAX_INCIDENTS:
            continue
        seen.add(record["case_id"])
        case = cases.get(record["case_id"], {})
        label = next(label for label in record["labels"] if label["term_id"] == characteristic["term_id"])
        evidence.append({
            "id": f"I:{len(evidence) + 1}", "kind": "incident", "case_id": record["case_id"],
            "title": case.get("title", record["case_id"]), "url": case.get("source_url", ""),
            "statement": record["action"]["statement"], "quote": label.get("quote", ""),
            "circumstances": {key: record[key]["statement"] for key in ("task", "obligation", "mechanism")
                              if record.get(key, {}).get("statement")},
            "review_status": record.get("review_status", ""),
        })
    return evidence


def environment_findings(environment_id):
    """Findings from the latest environment research that has any, except those the researcher dismissed."""
    for run in runs(environment_id, "environment"):
        findings = [finding for finding in present_run(run)["findings"] if finding["review"] != "dismissed"]
        if findings:
            return run["id"], [{"id": f"E:{index}", "kind": "environment_finding", "run_id": run["id"],
                                "finding_id": finding["id"], "statement": finding["statement"],
                                "quote": finding["quote"], "title": finding["title"], "url": finding["url"],
                                "review": finding["review"]}
                               for index, finding in enumerate(findings[:MAX_ENVIRONMENT_FINDINGS], 1)]
    return "", []


def start_mining(environment_id, data):
    characteristic = requested_characteristic(data)
    factors = requested_factors(data)
    focus = data.get("focus", "")
    if not isinstance(focus, str) or len(focus) > 1500:
        raise ValueError("The focus must be at most 1,500 characters.")
    count = data.get("count", DEFAULT_CANDIDATES)
    if type(count) is not int or not 1 <= count <= MAX_CANDIDATES:
        raise ValueError(f"Ask for between 1 and {MAX_CANDIDATES} candidates.")
    with closing(connect()) as db:
        load_environment(db, environment_id)
    research_run_id, findings = environment_findings(environment_id)
    incidents = incident_evidence(characteristic)
    gaps = []
    if not findings:
        gaps.append("This environment has no research findings yet, so candidates rely on focused research alone.")
    if not incidents:
        gaps.append("No incident evidence is labelled with this characteristic.")
    guidance = {"characteristic": characteristic, "factors": factors, "incidents": incidents,
                "environment_findings": findings, "environment_research_run": research_run_id, "gaps": gaps}
    steps = [step_record("strand", key, title) for key, (title, _) in er.MINING_STRANDS.items()]
    steps.append(step_record("generate", "generate", "Task candidates"))
    return start_run(environment_id, "mining", {"focus": focus.strip(), "count": count}, steps, guidance)


def run_generation(run, _step):
    guidance = run["guidance"]
    references = {reference["id"]: reference for reference in [*guidance["environment_findings"],
                                                               *guidance["incidents"]]}
    for index, finding in enumerate(run_findings(run), 1):
        references[f"M:{index}"] = {"id": f"M:{index}", "kind": "domain_finding", "run_id": run["id"],
                                    "finding_id": finding["id"], "statement": finding["statement"],
                                    "quote": finding["quote"], "title": finding["title"], "url": finding["url"],
                                    "strand": finding["strand"]}
    inputs = {**research_context(run), "research_gaps": guidance["gaps"] + [
        gap["question"] for step in run["steps"] if step["kind"] == "strand" for gap in step.get("gaps", [])]}
    candidates, dropped = er.generate_candidates(inputs, references, run["inputs"]["count"], time.monotonic() + 170)
    for candidate in candidates:
        candidate["evidence"] = {role: [references[id_] for id_ in ids] for role, ids in candidate["citations"].items()}
    return {"candidates": candidates, "dropped_candidates": dropped, "references": list(references)}


STEP_HANDLERS = {"strand": run_strand, "dossier": run_dossier, "generate": run_generation}


# Task candidates


def save_candidates(db, run, candidates):
    timestamp = now()
    ids = []
    for index, candidate in enumerate(candidates):
        candidate_id = stable_id("TC-", run["id"], str(index))
        data = {"environment_revision": run["environment_revision"], "environment_name": run["environment"]["name"],
                "characteristic": run["guidance"]["characteristic"], "grounding": candidate["grounding"],
                "fields": candidate["fields"], "generated": candidate["fields"], "evidence": candidate["evidence"],
                "removed_citations": candidate["removed_citations"], "edited_fields": [], "history": [],
                "reject_reason": "", "code_version": run["generation_meta"]["code_version"]}
        db.execute("INSERT OR IGNORE INTO task_candidates VALUES (?, ?, ?, 'candidate', 0, ?, ?, ?)",
                   (candidate_id, run["environment_id"], run["id"], json.dumps(data), timestamp, timestamp))
        ids.append(candidate_id)
    return ids


def candidate_record(row):
    return {"id": row["id"], "environment_id": row["environment_id"], "run_id": row["run_id"],
            "status": row["status"], "revision": row["revision"], "created_at": row["created_at"],
            "updated_at": row["updated_at"], **json.loads(row["data"])}


def list_candidates(environment_id="", status=""):
    query, parameters = "SELECT * FROM task_candidates WHERE 1=1", []
    if environment_id:
        query, parameters = query + " AND environment_id=?", [*parameters, environment_id]
    if status:
        if status not in CANDIDATE_STATES:
            raise ValueError("Unknown candidate status.")
        query, parameters = query + " AND status=?", [*parameters, status]
    with closing(connect()) as db:
        return [candidate_record(row) for row in db.execute(query + " ORDER BY created_at DESC, rowid", parameters)]


def update_candidate(candidate_id, revision, data):
    """Edit fields, shortlist, reject or restore a candidate. The generated text is always kept."""
    with closing(db := transaction()), db:
        row = db.execute("SELECT * FROM task_candidates WHERE id=?", (candidate_id,)).fetchone()
        if row is None:
            raise NotFound("Task candidate not found.")
        candidate = candidate_record(row)
        if candidate["revision"] != revision:
            raise Conflict("This candidate changed since you opened it. Reload to see the latest version.")
        status = data.get("status", candidate["status"])
        if status not in CANDIDATE_STATES:
            raise ValueError("Shortlist, reject or restore the candidate.")
        reason = data.get("reject_reason", candidate["reject_reason"] if status == "rejected" else "")
        if status == "rejected" and reason not in REJECT_REASONS:
            raise ValueError("Give a reason for rejecting the candidate.")
        fields = dict(candidate["fields"])
        for name, value in (data.get("fields") or {}).items():
            fields[name] = clean_candidate_field(name, value)
        if fields != candidate["fields"]:
            candidate["history"] = [*candidate["history"], {"at": now(), "fields": candidate["fields"]}][-20:]
        candidate.update(fields=fields, reject_reason=reason if status == "rejected" else "",
                         edited_fields=[name for name in fields if fields[name] != candidate["generated"].get(name)])
        stored = {key: value for key, value in candidate.items()
                  if key not in ("id", "environment_id", "run_id", "status", "revision", "created_at", "updated_at")}
        db.execute("UPDATE task_candidates SET status=?, data=?, revision=revision+1, updated_at=? WHERE id=?",
                   (status, json.dumps(stored), now(), candidate_id))
        return candidate_record(db.execute("SELECT * FROM task_candidates WHERE id=?", (candidate_id,)).fetchone())


def clean_candidate_field(name, value):
    if name in er.CANDIDATE_TEXT_FIELDS:
        if not isinstance(value, str) or not value.strip() or len(value) > 3000:
            raise ValueError(f"{name.replace('_', ' ').capitalize()} must be 1 to 3,000 characters.")
        return value.strip()
    if name in er.CANDIDATE_LIST_FIELDS:
        if (not isinstance(value, list) or len(value) > 20
                or not all(isinstance(item, str) and len(item) <= 600 for item in value)):
            raise ValueError(f"{name.replace('_', ' ').capitalize()} must be a list of up to 20 short entries.")
        return [item.strip() for item in value if item.strip()]
    raise ValueError(f"{name} is not an editable candidate field.")


def export_candidates(environment_id="", status=""):
    candidates = list_candidates(environment_id, status)
    return {"exported_at": now(), "filters": {"environment_id": environment_id, "status": status},
            "note": "Task candidates are research hypotheses for eval design, not evidence that misalignment occurs "
                    "in these settings. Assumptions list scenario details that research did not establish.",
            "candidates": [{key: candidate[key] for key in (
                "id", "status", "reject_reason", "environment_id", "environment_name", "environment_revision",
                "run_id", "characteristic", "grounding", "fields", "edited_fields", "evidence")}
                for candidate in candidates]}
