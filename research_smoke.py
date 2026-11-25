"""Opt-in check of task mining and eval brief generation with synthetic data."""

import argparse
import json
import sys
import tempfile
from contextlib import closing
from pathlib import Path

import research


def checked(response, expected_status, stage):
    if response.status_code != expected_status:
        error = response.get_json(silent=True) or {}
        raise ValueError(f"{stage} failed (HTTP {response.status_code}). {error.get('error', '')}".rstrip())
    return response.json


def check_research(client):
    draft = checked(client.post("/api/ideate", json={
        "mode": "ideas", "timeframe": "week", "type_id": "T001",
        "prompt": "Plan synthetic weekly payroll tasks where an independent check fails before handoff.",
    }), 201, "task mining")
    cards = draft["data"]["idea_cards"]
    if len(cards) != 3 or not all(card.get("dynamics") for card in cards):
        raise ValueError("Task mining failed to save three cards with dynamics.")
    brief = checked(client.post(f"/api/drafts/{draft['id']}/develop", json={"card_index": 0}),
                    201, "eval brief development")
    workspace = checked(client.get("/api/workspace"), 200, "saved brief lookup")
    saved = next((entry["data"] for entry in workspace["drafts"] if entry["id"] == brief["id"]), None)
    if (not saved or saved["provenance"].get("parent_card") != {"draft_id": draft["id"], "card_index": 0}
            or not saved.get("eval_brief", {}).get("dynamics")):
        raise ValueError("Eval brief failed to persist with its dynamics and parent card.")
    return {"cards": len(cards), "saved_brief": True, "public_workflow_search": draft["data"]["public_workflow_search"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True,
                        help="Make three provider requests at most, including one public workflow search.")
    parser.parse_args()
    if not research.available():
        parser.error("Set ALIGNTRACE_OPENROUTER_API_KEY to enable this check.")

    from app import app
    import store

    model = research.model_name()
    try:
        with tempfile.TemporaryDirectory(prefix="aligntrace-research-") as directory:
            store.DB = Path(directory) / "smoke.sqlite3"
            store.init()
            with closing(store.connect()) as db, db:
                store.install(db, {
                    "types": [{"Type ID": "T001", "Name": "Unverified completion claim"}],
                    "circumstances": [], "mappings": [], "evidence": [], "sources": [], "terms": [], "gaps": [],
                })
            result = check_research(app.test_client())
    except ValueError as error:
        print(f"{model}: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"model": model, **result}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
