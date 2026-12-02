"""The environment knowledge base: one deduplicated set of quoted findings per environment.

Research runs, mining runs and expert interviews all add to it. A finding is identified by its source and its quote, so
the same quote from the same source is one finding however often it is seen: each sighting adds provenance and any new
wording of the statement. Code, not the model, decides reviews, availability and relevance; nothing here calls a model.
"""

import json
import re
import threading
from contextlib import closing

import environments
import store
from research import environment_research as er
from workbook import now

SCHEMA = """
CREATE TABLE IF NOT EXISTS kb_findings (
    id TEXT PRIMARY KEY, environment_id TEXT NOT NULL REFERENCES environments(id) ON DELETE CASCADE,
    data TEXT NOT NULL, review TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS kb_findings_environment ON kb_findings(environment_id, created_at);
"""

SOURCE_TYPES = ("web", "interview", "document")
BASES = ("published", "observed", "procedure", "hearsay", "opinion")
ORGANISATION_SCOPES = er.ORGANISATION_SCOPES
ORIGINS = ("research_run", "mining_run", "interview")
REVIEW_STATES = environments.REVIEW_STATES
RUN_ORIGINS = {"environment": "research_run", "mining": "mining_run"}
INTERVIEW_REF = re.compile(r"interview:IV-[A-Za-z0-9-]{1,40}(#t=\d{2}:\d{2}:\d{2})?")
TEXT_LIMITS = {"source_ref": 2048, "title": 300, "quote": 1000, "statement": 700, "attribution": 300,
               "organisation": 200, "source_date": 40}
REQUIRED_TEXT = ("source_ref", "quote", "statement")
# Blank fields a later sighting may fill; the first-seen statement and quote never change.
FILLABLE = ("title", "attribution", "organisation", "source_date")
RECORD_COLUMNS = ("id", "environment_id", "review", "created_at", "updated_at")
STOPWORDS = frozenset("""
    the and for are but not you all any can her was one our out has have had his how its may who did yes she him
    they them their there then than that this with from into onto over under when where which while what will would
    should could been being were each other such only also more most some very just your about after before these
    those does done per via
""".split())

_schemas_ready = set()
_schema_lock = threading.Lock()


# Storage


def connect(*schemas):
    """A connection with the environment and knowledge-base tables, plus any extra `schemas`, created on first use."""
    db = environments.connect()
    for schema in (SCHEMA, *schemas):
        key = (str(store.DB), schema)
        if key not in _schemas_ready:
            with _schema_lock:
                db.executescript(schema)
                _schemas_ready.add(key)
    return db


def transaction(*schemas):
    """Like `connect`, holding SQLite's write lock; use as `with closing(db := transaction()), db:`."""
    db = connect(*schemas)
    db.execute("BEGIN IMMEDIATE")
    return db


def finding_record(row):
    return {"id": row["id"], "environment_id": row["environment_id"], "review": row["review"],
            "created_at": row["created_at"], "updated_at": row["updated_at"], **json.loads(row["data"])}


def stored_data(finding):
    return json.dumps({key: value for key, value in finding.items() if key not in RECORD_COLUMNS})


def load_finding(db, finding_id):
    row = db.execute("SELECT * FROM kb_findings WHERE id=?", (finding_id,)).fetchone()
    if row is None:
        raise environments.NotFound("Finding not found.")
    return finding_record(row)


def stored_findings(db, environment_id):
    """The environment's findings by ID, oldest first."""
    rows = db.execute("SELECT * FROM kb_findings WHERE environment_id=? ORDER BY created_at, rowid",
                      (environment_id,))
    return {row["id"]: finding_record(row) for row in rows}


def save_changes(db, before, after):
    """Insert new findings and update changed ones. Returns the IDs added and the IDs updated."""
    timestamp = now()
    added, updated = [], []
    for finding_id, finding in after.items():
        if finding_id not in before:
            db.execute("INSERT INTO kb_findings VALUES (?, ?, ?, ?, ?, ?)",
                       (finding_id, finding["environment_id"], stored_data(finding), finding["review"], timestamp,
                        timestamp))
            added.append(finding_id)
        elif finding != before[finding_id]:
            write_finding(db, finding, timestamp)
            updated.append(finding_id)
    return added, updated


def write_finding(db, finding, timestamp):
    db.execute("UPDATE kb_findings SET data=?, review=?, updated_at=? WHERE id=?",
               (stored_data(finding), finding["review"], timestamp, finding["id"]))


# Identity and merging (pure)


def finding_id(environment_id, source_ref, quote):
    return environments.stable_id("F-", environment_id, source_ref, er.compact(quote))


def unique(values):
    return list(dict.fromkeys(values))


def unique_dicts(items):
    """Items in order, without repeats; for unhashable items such as provenance entries and links."""
    kept = []
    for item in items:
        if item not in kept:
            kept.append(item)
    return kept


def is_blank(name, value):
    return not value or (name == "organisation_scope" and value == "unknown")


def absorb(existing, environment_id, fields, provenance):
    """A finding after one more sighting. New findings start unreviewed; known ones gain provenance and wording."""
    if existing is None:
        return {"id": finding_id(environment_id, fields["source_ref"], fields["quote"]),
                "environment_id": environment_id, **fields, "statements": [fields["statement"]],
                "provenance": [provenance], "review": "unreviewed", "review_by_user": False}
    merged = {**existing, "statements": unique([*existing["statements"], fields["statement"]]),
              "provenance": unique_dicts([*existing["provenance"], provenance])}
    for name in (*FILLABLE, "organisation_scope"):
        if is_blank(name, merged[name]) and not is_blank(name, fields[name]):
            merged[name] = fields[name]
    return merged


def merged_findings(known, environment_id, sightings):
    """Fold (fields, provenance) sightings into the known findings, deduplicating by source and quote."""
    findings = dict(known)
    for fields, provenance in sightings:
        key = finding_id(environment_id, fields["source_ref"], fields["quote"])
        findings[key] = absorb(findings.get(key), environment_id, fields, provenance)
    return findings


def carried_review(run_reviews):
    """A run-level review carried onto a finding: dismissed in any run wins, else accepted in any, else unreviewed."""
    for review in ("dismissed", "accepted"):
        if review in run_reviews:
            return review
    return "unreviewed"


def with_run_reviews(findings, run_reviews):
    """Apply carried run reviews to the findings whose review the user has not set in the knowledge base."""
    return {key: ({**finding, "review": carried_review(run_reviews[key])}
                  if key in run_reviews and not finding["review_by_user"] else finding)
            for key, finding in findings.items()}


# Research and mining runs


def runs_oldest_first(environment_id):
    # `runs` lists newest first (by rowid within one second); reverse each before the stable sort by time.
    every_run = [run for kind in ("environment", "mining") for run in environments.runs(environment_id, kind)[::-1]]
    return sorted(every_run, key=lambda run: run["created_at"])


def web_finding(finding):
    """KB fields of a quote-verified finding from a research or mining run."""
    return {"source_type": "web", "source_ref": finding["url"], "title": finding.get("title", ""),
            "quote": er.compact(finding["quote"]), "statement": finding["statement"], "kind": finding["kind"],
            "basis": "published", "attribution": "", "organisation": finding.get("organisation", ""),
            "organisation_scope": finding.get("organisation_scope", "unknown"),
            "source_date": finding.get("source_date", "")}


def run_sightings(environment_id):
    """Every run finding of the environment, oldest run first, as (fields, provenance, run review)."""
    sightings = []
    for run in runs_oldest_first(environment_id):
        for finding in environments.run_findings(run):
            provenance = {"origin": RUN_ORIGINS[run["kind"]], "id": run["id"], "local_id": finding["id"]}
            sightings.append((web_finding(finding), provenance, run["reviews"].get(finding["id"], "unreviewed")))
    return sightings


def reviews_by_finding(environment_id, sightings):
    reviews = {}
    for fields, _provenance, review in sightings:
        reviews.setdefault(finding_id(environment_id, fields["source_ref"], fields["quote"]), []).append(review)
    return reviews


def sync_from_runs(environment_id):
    """Ingest every research- and mining-run finding into the knowledge base. Idempotent; safe on every read.

    Returns how many run findings were seen and which KB findings were added or updated.
    """
    sightings = run_sightings(environment_id)
    with closing(db := transaction()), db:
        environments.load_environment(db, environment_id)
        known = stored_findings(db, environment_id)
        merged = merged_findings(known, environment_id, [(fields, provenance) for fields, provenance, _ in sightings])
        merged = with_run_reviews(merged, reviews_by_finding(environment_id, sightings))
        added, updated = save_changes(db, known, merged)
    return {"seen": len(sightings), "added": added, "updated": updated}


def deselected_run_ids(environment_id):
    """Research runs the researcher chose not to use in task mining."""
    return {run["id"] for run in environments.runs(environment_id, "environment")
            if not environments.used_in_mining(run)}


def is_available(finding, deselected):
    """A finding is available unless every sighting is in a research run deselected for mining."""
    return any(not (source["origin"] == "research_run" and source["id"] in deselected)
               for source in finding["provenance"])


# Interviews and documents


def clean_text(data, name, limit, *, required=False, label=""):
    """A stripped text field of `data`. Raises ValueError with a user-facing message."""
    label = label or name.replace("_", " ").capitalize()
    value = data.get(name, "")
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{label} must be text of at most {limit:,} characters.")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{label} is required.")
    return value


def choice(data, name, options, default=None):
    value = data.get(name, default)
    if value not in options:
        raise ValueError(f"{name.replace('_', ' ').capitalize()} must be one of: {', '.join(options)}.")
    return value


def clean_source_ref(source_type, source_ref):
    if source_type == "interview" and not INTERVIEW_REF.fullmatch(source_ref):
        raise ValueError("An interview finding's source is “interview:IV-…”, optionally followed by "
                         "“#t=HH:MM:SS”.")
    return source_ref


def clean_finding(entry):
    """Validated KB fields and the caller's local ID for one finding. Raises ValueError."""
    if not isinstance(entry, dict):
        raise ValueError("Each finding must be an object.")
    source_type = choice(entry, "source_type", SOURCE_TYPES)
    text = {name: clean_text(entry, name, limit, required=name in REQUIRED_TEXT) for name, limit in TEXT_LIMITS.items()}
    fields = {"source_type": source_type, **text, "quote": er.compact(text["quote"]),
              "source_ref": clean_source_ref(source_type, text["source_ref"]),
              "kind": choice(entry, "kind", er.FINDING_KINDS),
              "basis": "published" if source_type == "web" else choice(entry, "basis", BASES),
              "organisation_scope": choice(entry, "organisation_scope", ORGANISATION_SCOPES, "unknown")}
    return fields, clean_text(entry, "local_id", 80)


def clean_provenance(provenance):
    if not isinstance(provenance, dict):
        raise ValueError("Say where the findings came from.")
    return {"origin": choice(provenance, "origin", ORIGINS), "id": clean_text(provenance, "id", 80, required=True)}


def add_findings(environment_id, findings, provenance):
    """Add findings from one source (an interview, say), deduplicated like run findings. Returns them as stored.

    `provenance` is `{origin, id}`; each finding may carry its own `local_id`.
    """
    if not isinstance(findings, list):
        raise ValueError("Give the findings as a list.")
    origin = clean_provenance(provenance)
    sightings = [(fields, {**origin, "local_id": local_id}) for fields, local_id in map(clean_finding, findings)]
    with closing(db := transaction()), db:
        environments.load_environment(db, environment_id)
        known = stored_findings(db, environment_id)
        merged = merged_findings(known, environment_id, sightings)
        save_changes(db, known, merged)
    keys = unique(finding_id(environment_id, fields["source_ref"], fields["quote"]) for fields, _ in sightings)
    return [get_finding(key) for key in keys]


# Reading and reviewing


def list_findings(environment_id, *, include_dismissed=True, available_only=False):
    """The environment's findings, oldest first."""
    with closing(connect()) as db:
        environments.load_environment(db, environment_id)
        findings = list(stored_findings(db, environment_id).values())
    if not include_dismissed:
        findings = [finding for finding in findings if finding["review"] != "dismissed"]
    if available_only:
        deselected = deselected_run_ids(environment_id)
        findings = [finding for finding in findings if is_available(finding, deselected)]
    return findings


def get_finding(finding_id):
    with closing(connect()) as db:
        return load_finding(db, finding_id)


def review_finding(finding_id, review):
    """Record the user's review. It is never replaced by reviews carried over from runs."""
    if review not in REVIEW_STATES:
        raise ValueError("Mark the finding accepted, dismissed or unreviewed.")
    with closing(db := transaction()), db:
        finding = load_finding(db, finding_id)
        write_finding(db, {**finding, "review": review, "review_by_user": True}, now())
    return get_finding(finding_id)


# Relevance for task mining


def significant_words(text):
    return {word for word in re.findall(r"[a-z0-9]+", text.casefold()) if len(word) > 2 and word not in STOPWORDS}


def overlap(words, finding):
    return len(words & significant_words(" ".join([finding["statement"], finding["quote"], finding["title"]])))


def relevant_findings(environment_id, text, limit):
    """Available, non-dismissed findings for mining: accepted first, then by word overlap with `text`, then newest."""
    words = significant_words(text)
    newest_first = list_findings(environment_id, include_dismissed=False, available_only=True)[::-1]
    ranked = sorted(newest_first, key=lambda finding: (finding["review"] != "accepted", -overlap(words, finding)))
    return ranked[:limit]
