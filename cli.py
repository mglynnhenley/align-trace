"""Server-side commands behind `python app.py {import-workbook|ideate|discover-incidents|profile-incidents|backup}`."""

import json
import sys
from contextlib import closing

from werkzeug.exceptions import HTTPException

import store
import workbook
from routes.common import db, get_incident
from routes.ideation import create_ideation_draft
from routes.incident_analysis import run_incident_profile
from routes.incidents import discover_incidents

USAGE = "Usage: python app.py {import-workbook|ideate|discover-incidents|profile-incidents|backup}"


def main(app, argv):
    """Run one command; returns an exit status or a message for SystemExit."""
    commands = {
        "import-workbook": import_workbook,
        "ideate": ideate_from_stdin,
        "discover-incidents": discover,
        "profile-incidents": profile_unprofiled_incidents,
        "backup": back_up_database,
    }
    if len(argv) != 1 or argv[0] not in commands:
        return USAGE
    return commands[argv[0]](app)


def back_up_database(_app):
    target = store.backup()
    print(f"Backed up {store.DB} to {target}" if target else f"No database at {store.DB} yet; nothing to back up.")
    return 0


def import_workbook(_app):
    store.init()
    catalog = workbook.fetch()
    with closing(store.connect()) as connection, connection:
        print("Workbook revision", store.install(connection, catalog))
    return 0


def ideate_from_stdin(app):
    """Create one ideation draft per JSON line on stdin, printing each saved draft as JSON."""
    failed = False
    for number, line in enumerate(sys.stdin, 1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            with app.app_context():
                result = create_ideation_draft(data)
            print(json.dumps({"id": result["id"], **result["data"]}, ensure_ascii=False), flush=True)
        except (HTTPException, ValueError, LookupError) as error:
            print(f"Line {number}: {error_text(error)}", file=sys.stderr)
            failed = True
    return int(failed)


def discover(app):
    try:
        with app.app_context():
            stats = discover_incidents()
            print(json.dumps(stats))
    except (HTTPException, store.WorkbookNotImported) as error:
        return error_text(error)
    return int(stats["feed_status"] == "unavailable")


def profile_unprofiled_incidents(app):
    """Profile every incident not yet profiled; one provider call each. Re-runs skip finished work."""
    failed = 0
    with app.app_context():
        rows = db().execute("SELECT id, revision FROM incidents ORDER BY created_at, rowid").fetchall()
        for row in rows:
            if get_incident(row["id"])["documentation"]["status"] != "unprofiled":
                continue
            try:
                status = run_incident_profile(row["id"], row["revision"])["documentation"]["status"]
                print(f"{row['id']}: {status}", flush=True)
            except HTTPException as error:
                failed += 1
                print(f"{row['id']}: {error.description}", file=sys.stderr, flush=True)
    return int(bool(failed))


def error_text(error):
    return error.description if isinstance(error, HTTPException) else str(error)
