"""Persistent workbench data. Workbook revisions are immutable."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from workbook import digest, now

DB = Path(os.environ.get("ALIGNTRACE_DB", Path.home() / ".local/share/aligntrace/aligntrace.sqlite3"))

# Types that explain why behaviour occurred (emergent misalignment, alignment faking) rather than
# describe what an agent did. They stay in the taxonomy as research context but are never incident labels.
EXPLANATION_TYPE_IDS = frozenset({"T005", "T009"})

SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog_versions (
    id TEXT PRIMARY KEY, data TEXT NOT NULL, imported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workbook_state (
    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
    version TEXT NOT NULL REFERENCES catalog_versions(id), synced_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY, request_id TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
    evidence TEXT NOT NULL, source_url TEXT NOT NULL, context TEXT NOT NULL,
    suggestions TEXT NOT NULL, type_ids TEXT NOT NULL DEFAULT '[]',
    circumstance_ids TEXT NOT NULL DEFAULT '[]', review_note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','excluded')),
    catalog_version TEXT NOT NULL REFERENCES catalog_versions(id),
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY, input_hash TEXT UNIQUE NOT NULL, evidence_id TEXT NOT NULL,
    catalog_version TEXT NOT NULL REFERENCES catalog_versions(id),
    data TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS archived_task_ideas (
    draft_id TEXT PRIMARY KEY REFERENCES drafts(id) ON DELETE CASCADE,
    archived_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS industry_ideas (
    id TEXT PRIMARY KEY, industry TEXT NOT NULL, title TEXT NOT NULL,
    brief TEXT NOT NULL, source_url TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conditions (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, statement TEXT NOT NULL,
    basis TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS condition_incidents (
    condition_id TEXT NOT NULL REFERENCES conditions(id) ON DELETE CASCADE,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    PRIMARY KEY (condition_id, incident_id)
);
CREATE TABLE IF NOT EXISTS incident_sources (
    incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    publisher TEXT NOT NULL, source_key TEXT NOT NULL,
    url TEXT NOT NULL, title TEXT NOT NULL, excerpt TEXT NOT NULL, published_at TEXT NOT NULL,
    case_specific INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (incident_id, publisher, source_key)
);
CREATE TABLE IF NOT EXISTS incident_review_facts (
    incident_id TEXT PRIMARY KEY REFERENCES incidents(id) ON DELETE CASCADE,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incident_classifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    input_revision INTEGER NOT NULL, result_revision INTEGER NOT NULL,
    data TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS classifications_incident ON incident_classifications(incident_id, id);
CREATE INDEX IF NOT EXISTS incidents_status ON incidents(status, created_at);
CREATE INDEX IF NOT EXISTS drafts_evidence ON drafts(evidence_id);
"""


BACKUPS_KEPT = 20


def backup(directory=None, keep=BACKUPS_KEPT):
    """Copy the database to a timestamped file with SQLite's online backup, keeping the newest `keep` copies.

    Returns the new file's path, or None when there is no database yet. Safe while the server is running.
    """
    if not DB.exists():
        return None
    directory = Path(directory) if directory else DB.parent / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{DB.stem}-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3"
    with closing(sqlite3.connect(DB, timeout=10)) as source, closing(sqlite3.connect(target)) as copy:
        source.backup(copy)
    prune_backups(directory, keep)
    return target


def prune_backups(directory, keep):
    copies = sorted(Path(directory).glob(f"{DB.stem}-*.sqlite3"))
    for old in copies[:-keep] if keep else copies:
        old.unlink()


def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init():
    with closing(connect()) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        if not has_column(db, "incident_sources", "case_specific"):
            db.execute("ALTER TABLE incident_sources ADD COLUMN case_specific INTEGER NOT NULL DEFAULT 0")
        if not has_column(db, "incidents", "classification_source"):
            db.execute("ALTER TABLE incidents ADD COLUMN classification_source TEXT NOT NULL DEFAULT 'legacy'")
        backfill_suggested_labels(db)


def has_column(db, table, column):
    return any(row["name"] == column for row in db.execute(f"PRAGMA table_info({table})"))


def incident_catalog(catalog):
    """Return a copy of the catalog whose types are limited to observable behaviour."""
    return {**catalog, "types": [row for row in catalog.get("types", []) if row["Type ID"] not in EXPLANATION_TYPE_IDS]}


def suggested_labels(catalog, suggestions):
    """Return unique suggested IDs belonging to the incident's pinned taxonomy, behaviour types only."""
    if not isinstance(suggestions, dict):
        return ([], [])
    catalog = incident_catalog(catalog)
    result = []
    for collection, id_field in (("types", "Type ID"), ("circumstances", "Circumstance ID")):
        valid = {row[id_field] for row in catalog.get(collection, [])}
        candidates = suggestions.get(collection, [])
        if not isinstance(candidates, list):
            candidates = []
        result.append(list(dict.fromkeys(
            item["id"] for item in candidates
            if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"] in valid
        )))
    return tuple(result)


def unlabeled_intake(row):
    """True for pending intake that nobody has reviewed or labelled yet."""
    return (row["status"] == "pending" and row["revision"] == 0
            and not json.loads(row["type_ids"]) and not json.loads(row["circumstance_ids"]))


def apply_suggested_labels(db, row, catalog):
    """Label an incident from its stored suggestions without changing its revision."""
    types, circumstances = suggested_labels(catalog, json.loads(row["suggestions"]))
    if types or circumstances:
        db.execute("UPDATE incidents SET type_ids=?, circumstance_ids=? WHERE id=?",
                   (json.dumps(types), json.dumps(circumstances), row["id"]))


def backfill_suggested_labels(db):
    """Classify untouched legacy intake without changing review decisions or revisions."""
    catalogs = {}
    for row in db.execute("SELECT * FROM incidents WHERE status='pending' AND revision=0").fetchall():
        if not unlabeled_intake(row):
            continue
        version = row["catalog_version"]
        if version not in catalogs:
            catalogs[version] = catalog_at(db, version)
        apply_suggested_labels(db, row, catalogs[version])


def install(db, catalog):
    version, data = digest(catalog)
    timestamp = now()
    db.execute("INSERT OR IGNORE INTO catalog_versions VALUES(?, ?, ?)", (version, data, timestamp))
    db.execute(
        """INSERT INTO workbook_state VALUES(1, ?, ?)
           ON CONFLICT(singleton) DO UPDATE SET version=excluded.version, synced_at=excluded.synced_at""",
        (version, timestamp),
    )
    return version


class WorkbookNotImported(LookupError):
    pass


def current(db):
    try:
        row = db.execute(
            """SELECT data, version, synced_at FROM workbook_state
               JOIN catalog_versions ON catalog_versions.id=workbook_state.version WHERE singleton=1"""
        ).fetchone()
    except sqlite3.OperationalError:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='workbook_state'").fetchone():
            raise
        row = None
    if row is None:
        raise WorkbookNotImported(
            "The workbook has not been imported. Choose Sync workbook or run "
            "`python app.py import-workbook` on the server."
        )
    return json.loads(row["data"]), row["version"], row["synced_at"]


def catalog_at(db, version):
    return json.loads(db.execute("SELECT data FROM catalog_versions WHERE id=?", (version,)).fetchone()["data"])


def decode(row, fields):
    result = dict(row)
    result.pop("request_id", None)
    for field in fields:
        result[field] = json.loads(result[field])
    return result


def incident(row):
    return decode(row, ("suggestions", "type_ids", "circumstance_ids"))


def conditions(db, condition_id=None):
    sql = """SELECT conditions.*, incident_id FROM conditions
             JOIN condition_incidents ON condition_id=conditions.id"""
    parameters = ()
    if condition_id is not None:
        sql += " WHERE conditions.id=?"
        parameters = (condition_id,)
    records = {}
    for row in db.execute(sql + " ORDER BY title COLLATE NOCASE, conditions.id, incident_id", parameters):
        record = dict(row)
        incident_id = record.pop("incident_id")
        records.setdefault(row["id"], {**record, "incident_ids": []})["incident_ids"].append(incident_id)
    return list(records.values())
