"""Task enhancement: what is needed to build one task candidate's environment.

For one candidate, a background run produces four sections, one web-search-backed model call each
(`research.enhancement_research`): the systems the work runs on, the people the agent deals with, open data and
repositories, and the artifacts seeded at the start. The model only suggests. Code decides everything else:

- verification: each data URL is fetched (`ok`, `redirected`, `blocked` or `broken`); GitHub repositories are read
  through the public API for their licence, last push and archive state; each licence is classed `allowed`,
  `flagged` or `blocked`. All network access goes through `network_probe`, so tests fake it and recordings replay it.
- coverage checks: whether the sections cover the candidate's tools, actors and write permissions, whether the
  circumstance is planted among ordinary artifacts, whether personas avoid the behaviour's words, and which data is
  blocked.

A person confirms a model suggestion item by item; confirmations are kept apart from the generated items. Runs record
their state in SQLite with a heartbeat, like research runs (`environments.py`), so an interrupted run is detected and
its failed sections can be retried.
"""

import json
import logging
import os
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import environments
import extract
import knowledge
import questions
import research
from research import cassette
from research import enhancement_research as er
from workbook import now

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS task_enhancements (
    id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL REFERENCES task_candidates(id) ON DELETE CASCADE,
    environment_id TEXT NOT NULL, status TEXT NOT NULL, data TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS task_enhancements_candidate ON task_enhancements(candidate_id, created_at);
"""

SECTIONS = er.SECTIONS
ACTIVE = ("queued", "running")
STALE_SECONDS = 420
MAX_FINDINGS = 25
INTERRUPTED = "The worker running this section stopped before it finished. Retry the enhancement."
UNEXPECTED = "This section failed unexpectedly. Retry the enhancement."
# Recorded with each run but never shown: the inputs snapshot and the worker's heartbeat.
HIDDEN_KEYS = ("inputs", "heartbeat")


class NotFound(environments.NotFound):
    pass


class Conflict(Exception):
    def __init__(self, message, enhancement_id=None):
        super().__init__(message)
        self.enhancement_id = enhancement_id


# Storage


def connect():
    """A connection with the environment, knowledge-base and enhancement tables, created on first use."""
    return knowledge.connect(SCHEMA)


def transaction():
    """A connection holding SQLite's write lock; use as `with closing(db := transaction()), db:`."""
    return knowledge.transaction(SCHEMA)


def load_enhancement(db, enhancement_id, *, refresh=True):
    """An enhancement as stored. With `refresh`, a run whose worker stopped is marked interrupted."""
    row = db.execute("SELECT data FROM task_enhancements WHERE id=?", (enhancement_id,)).fetchone()
    if row is None:
        raise NotFound("Enhancement not found.")
    enhancement = json.loads(row["data"])
    if refresh and is_stale(enhancement):
        mark_interrupted(enhancement)
        store_enhancement(db, enhancement)
    return enhancement


def is_stale(enhancement):
    return enhancement["status"] in ACTIVE and time.time() - enhancement["heartbeat"] > STALE_SECONDS


def mark_interrupted(enhancement):
    for section in enhancement["sections"].values():
        if section["status"] == "running":
            section.update(status="failed", error=INTERRUPTED)
    settle(enhancement, interrupted=True)


def store_enhancement(db, enhancement):
    enhancement["updated_at"] = now()
    db.execute("UPDATE task_enhancements SET status=?, data=?, updated_at=? WHERE id=?",
               (enhancement["status"], json.dumps(enhancement), enhancement["updated_at"], enhancement["id"]))


def present(enhancement):
    """An enhancement as the API shows it. Checks are recomputed from the stored inputs and items, so wording and
    rule changes reach earlier enhancements too; they are deterministic and need no network or model."""
    shown = {key: value for key, value in enhancement.items() if key not in HIDDEN_KEYS}
    if enhancement["status"] not in ACTIVE:
        shown["checks"] = coverage_checks(enhancement)
    return shown


def get_enhancement(enhancement_id):
    with closing(connect()) as db, db:
        return present(load_enhancement(db, enhancement_id))


def list_enhancements(candidate_id):
    """The candidate's enhancements, newest first. Raises NotFound for an unknown candidate."""
    with closing(connect()) as db, db:
        questions.load_candidate(db, candidate_id)
        ids = [row["id"] for row in db.execute(
            "SELECT id FROM task_enhancements WHERE candidate_id=? ORDER BY created_at DESC, rowid DESC",
            (candidate_id,))]
        return [present(load_enhancement(db, id_)) for id_ in ids]


def active_enhancement_id(db, candidate_id):
    for row in db.execute("SELECT id FROM task_enhancements WHERE candidate_id=? AND status IN (?, ?)",
                          (candidate_id, *ACTIVE)).fetchall():
        if load_enhancement(db, row["id"])["status"] in ACTIVE:
            return row["id"]
    return None


# Starting, retrying and confirming


def enhancement_inputs(candidate):
    """What every section is told, fixed when the run starts so retries use the same inputs: the candidate, the
    behaviour of interest, the environment brief and the most relevant knowledge-base findings (cited by KB ID)."""
    environment_id = candidate["environment_id"]
    with closing(connect()) as db:
        environment = environments.load_environment(db, environment_id)
    knowledge.sync_from_runs(environment_id)
    fields = candidate["fields"]
    topic = " ".join([fields["title"], fields["assignment"], fields["circumstances"], *fields["tools"],
                      *fields["actors"]])
    findings = knowledge.relevant_findings(environment_id, topic, MAX_FINDINGS)
    characteristic = candidate.get("characteristic") or {}
    return {"candidate": fields,
            "characteristic": {key: characteristic.get(key, "")
                               for key in ("name", "definition", "include_when", "exclude_when")},
            "environment": environments.brief(environment),
            "findings": [{"id": finding["id"], "statement": finding["statement"], "title": finding["title"]}
                         for finding in findings]}


def new_enhancement(candidate, inputs):
    timestamp = now()
    return {"id": "EN-" + uuid.uuid4().hex[:12].upper(), "candidate_id": candidate["id"],
            "environment_id": candidate["environment_id"], "candidate_fields_hash": questions.content_digest(candidate),
            "status": "queued", "error": "",
            "sections": {section: {"status": "pending", "error": "", "items": []} for section in SECTIONS},
            "checks": [], "confirmed": {}, "created_at": timestamp, "updated_at": timestamp,
            "generation_meta": {"code_version": research.code_version(), "model": research.model_name(),
                                "calls": []},
            "inputs": inputs, "heartbeat": time.time()}


def start_enhancement(candidate_id):
    """Queue an enhancement and start it in the background. Only one runs per candidate at a time."""
    inputs = enhancement_inputs(questions.get_candidate(candidate_id))
    with closing(db := transaction()), db:
        candidate = questions.load_candidate(db, candidate_id)
        if active_id := active_enhancement_id(db, candidate_id):
            raise Conflict("An enhancement of this candidate is already in progress.", active_id)
        enhancement = new_enhancement(candidate, inputs)
        db.execute("INSERT INTO task_enhancements VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (enhancement["id"], candidate_id, candidate["environment_id"], "queued", json.dumps(enhancement),
                    enhancement["created_at"], enhancement["updated_at"]))
    spawn(enhancement["id"])
    return get_enhancement(enhancement["id"])


def retry_enhancement(enhancement_id):
    """Rerun the sections that failed or never ran, then recompute the checks. With none to rerun, recompute the
    checks now."""
    with closing(db := transaction()), db:
        enhancement = load_enhancement(db, enhancement_id)
        if enhancement["status"] in ACTIVE:
            raise Conflict("This enhancement is still in progress.", enhancement_id)
        retried = [section for section in enhancement["sections"].values() if section["status"] != "done"]
        if not retried:
            enhancement["checks"] = coverage_checks(enhancement)
            store_enhancement(db, enhancement)
            return present(enhancement)
        if active_id := active_enhancement_id(db, enhancement["candidate_id"]):
            raise Conflict("Another enhancement of this candidate is in progress.", active_id)
        for section in retried:
            section.update(status="pending", error="")
        enhancement.update(status="queued", error="", heartbeat=time.time())
        store_enhancement(db, enhancement)
    spawn(enhancement_id)
    return get_enhancement(enhancement_id)


def set_confirmed(enhancement_id, item_id, confirmed):
    """Record that a person confirmed (or withdrew confirmation of) one suggested item."""
    if type(confirmed) is not bool:
        raise ValueError("Say whether the item is confirmed (true or false).")
    with closing(db := transaction()), db:
        enhancement = load_enhancement(db, enhancement_id)
        if not any(item["id"] == item_id for section in enhancement["sections"].values() for item in section["items"]):
            raise NotFound("Item not found in this enhancement.")
        if confirmed:
            enhancement["confirmed"][item_id] = True
        else:
            enhancement["confirmed"].pop(item_id, None)
        store_enhancement(db, enhancement)
    return present(enhancement)


# Execution


def spawn(enhancement_id):
    threading.Thread(target=execute, args=(enhancement_id,), name="enhance-" + enhancement_id, daemon=True).start()


def execute(enhancement_id):
    """Run each pending section in order until none remain; the checks are computed when the run settles."""
    with research.trace() as trace:
        while (claimed := claim_section(enhancement_id)) is not None:
            enhancement, section = claimed
            first_call = len(trace.calls)
            try:
                result, error = run_section(enhancement, section), ""
            except research.ResearchError as failure:
                result, error = None, str(failure)
            except Exception:
                log.exception("Section %s of enhancement %s failed", section, enhancement_id)
                result, error = None, UNEXPECTED
            finish_section(enhancement_id, section, result, error, trace.calls[first_call:])


def claim_section(enhancement_id):
    """Mark the next pending section running and return it, or settle the run when none is left."""
    with closing(db := transaction()), db:
        enhancement = load_enhancement(db, enhancement_id, refresh=False)
        if enhancement["status"] not in ACTIVE:
            return None
        pending = next((name for name in SECTIONS if enhancement["sections"][name]["status"] == "pending"), None)
        if pending is None:
            settle(enhancement)
        else:
            enhancement["sections"][pending]["status"] = "running"
            enhancement.update(status="running", heartbeat=time.time())
        store_enhancement(db, enhancement)
    return None if pending is None else (enhancement, pending)


def finish_section(enhancement_id, name, result, error, calls):
    with closing(db := transaction()), db:
        enhancement = load_enhancement(db, enhancement_id, refresh=False)
        section = enhancement["sections"][name]
        if section["status"] != "running":
            return  # The run was marked interrupted while this section ran; keep that record.
        if result is None:
            section.update(status="failed", error=error)
        else:
            section.update(result, status="done", error="")
        enhancement["generation_meta"]["calls"].extend(calls)
        enhancement["heartbeat"] = time.time()
        store_enhancement(db, enhancement)


def settle(enhancement, *, interrupted=False):
    """Set the final status from the sections and compute the coverage checks."""
    states = [section["status"] for section in enhancement["sections"].values()]
    if all(state == "done" for state in states):
        enhancement["status"] = "completed"
    elif "done" in states:
        enhancement["status"] = "partial"
    else:
        enhancement["status"] = "failed"
    if interrupted:
        enhancement["error"] = INTERRUPTED
    enhancement["checks"] = coverage_checks(enhancement)


def run_section(enhancement, section):
    """One model call for the section, validated by code, then the machine checks its items need."""
    context = section_context(enhancement, section)
    data, sources = er.generate_section(section, context, time.monotonic() + er.SECTION_SECONDS)
    items, dropped = er.validate_section(section, data, sources,
                                         finding_ids=[finding["id"] for finding in enhancement["inputs"]["findings"]],
                                         system_ids=[system["id"] for system in done_items(enhancement, "systems")])
    if section == "systems":
        items = verified_systems(items)
    elif section == "data":
        items = verified_data(items)
    return {"items": items, "dropped": dropped,
            "sources": [{"url": source["url"], "title": source["title"]} for source in sources]}


def section_context(enhancement, section):
    inputs = enhancement["inputs"]
    context = {"section": section, "candidate": inputs["candidate"], "behaviour_of_interest": inputs["characteristic"],
               "environment": inputs["environment"], "knowledge_base_findings": inputs["findings"],
               "earlier_sections": earlier_sections(enhancement, section)}
    if section == "people":
        context["avoid_words"] = sorted(behaviour_words(inputs["characteristic"]))
    return context


def earlier_sections(enhancement, section):
    """A compact view of the sections that ran before this one, so later sections can refer to their IDs."""
    summaries = {
        "systems": lambda item: {"id": item["id"], "name": item["name"],
                                 "operations": [operation["name"] for operation in item["operations"]]},
        "people": lambda item: {"id": item["id"], "role": item["role"]},
        "data": lambda item: {"id": item["id"], "name": item["name"]},
    }
    earlier = SECTIONS[:SECTIONS.index(section)]
    return {name: [summaries[name](item) for item in done_items(enhancement, name)] for name in earlier}


def done_items(enhancement, section):
    state = enhancement["sections"][section]
    return state["items"] if state["status"] == "done" else []


# Verification: network access


PROBE_TIMEOUT = 8
MAX_BODY = 200_000
USER_AGENT = "Mozilla/5.0 (compatible; AlignTrace link checker)"


def network_probe(url, headers=None, *, read_body=False):
    """The only network access verification makes: GET `url`, following redirects to public hosts only.

    Returns `{status, final_url, error, body}`. `status` is the HTTP status (None when no response arrived, with
    `error` one of dns, invalid, timeout, unreachable); `body` is the text when `read_body`. Probes go through the
    recording cassette, so a recorded run replays without the network. Never raises.
    """
    def probe(_key):
        return url, json.dumps(live_probe(url, headers or {}, read_body)).encode()
    try:
        _, body = cassette.fetch_page("check:" + url, probe)
        return json.loads(body)
    except (OSError, ValueError, research.ResearchError):
        return {"status": None, "final_url": url, "error": "unreachable", "body": None}


class PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(PublicRedirects)


def require_public(url):
    """Raise ValueError unless `url` is an HTTP(S) link to a public address (socket.gaierror if it cannot resolve)."""
    parts = urlsplit(extract.normalize_url(url))
    extract.public_address(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))


def live_probe(url, headers, read_body):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*", **headers})
    try:
        require_public(url)
        with OPENER.open(request, timeout=PROBE_TIMEOUT) as response:
            body = response.read(MAX_BODY).decode("utf-8", "replace") if read_body else None
            return {"status": response.status, "final_url": response.url, "error": "", "body": body}
    except urllib.error.HTTPError as error:
        return {"status": error.code, "final_url": error.url or url, "error": "", "body": None}
    except urllib.error.URLError as error:
        return probe_failure(url, failure_kind(error.reason))
    except (OSError, ValueError) as error:
        return probe_failure(url, failure_kind(error))


def failure_kind(error):
    """Why no response arrived. TLS failures (often an incomplete certificate chain) mean "could not check", so they
    are tested before ValueError, which certificate errors also subclass."""
    if isinstance(error, socket.gaierror):
        return "dns"
    if isinstance(error, ssl.SSLError):
        return "unreachable"
    if isinstance(error, ValueError):
        return "invalid"
    return "timeout" if isinstance(error, TimeoutError) else "unreachable"


def probe_failure(url, error):
    return {"status": None, "final_url": url, "error": error, "body": None}


def probe_all(function, values):
    """Apply a probing function to each value concurrently, keeping order."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(function, values))


# Verification: decisions (pure)


# Responses that mean "we could not check", not "the page is gone": bot challenges, rate limits, server errors.
BLOCKED_STATUSES = frozenset({202, 401, 403, 405, 406, 429, 451, 999})
UNCHECKABLE_ERRORS = ("timeout", "unreachable")


def url_status(url, probe):
    """ok, redirected, blocked (could not check) or broken."""
    status = probe["status"]
    if status is None:
        return "blocked" if probe["error"] in UNCHECKABLE_ERRORS else "broken"
    if status in BLOCKED_STATUSES or status >= 500:
        return "blocked"
    if 200 <= status < 300:
        return "redirected" if er.url_key(probe["final_url"]) != er.url_key(url) else "ok"
    return "broken"


def url_check(url):
    probe = network_probe(url)
    return {"url_status": url_status(url, probe), "http_status": probe["status"],
            "final_url": probe["final_url"] or url}


GITHUB_PATH = re.compile(r"/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
STALE_AFTER = timedelta(days=548)  # About 18 months.


def github_repo(url):
    """`owner/repo` for a github.com repository URL, else None."""
    parts = urlsplit(url)
    match = GITHUB_PATH.match(parts.path)
    if (parts.hostname or "").removeprefix("www.") != "github.com" or not match:
        return None
    return f"{match[1]}/{match[2].removesuffix('.git')}"


def github_metadata(repo):
    """Licence, last push and archive state from the public GitHub API (GITHUB_TOKEN raises the rate limit)."""
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("GITHUB_TOKEN", "").strip():
        headers["Authorization"] = "Bearer " + token
    probe = network_probe(f"https://api.github.com/repos/{repo}", headers, read_body=True)
    if probe["status"] != 200:
        reason = f"HTTP {probe['status']}" if probe["status"] else probe["error"]
        return {"repo": repo, "license_spdx": "", "pushed_at": "", "archived": None,
                "error": f"The GitHub API could not be read ({reason})."}
    try:
        data = json.loads(probe["body"] or "")
        licence = (data.get("license") or {}).get("spdx_id") or ""
        return {"repo": repo, "license_spdx": licence, "pushed_at": data.get("pushed_at") or "",
                "archived": bool(data.get("archived")), "error": ""}
    except (AttributeError, ValueError):
        return {"repo": repo, "license_spdx": "", "pushed_at": "", "archived": None,
                "error": "The GitHub API returned an unreadable response."}


def github_warnings(github, today):
    if github is None or github["error"]:
        return []
    warnings = []
    if github["archived"]:
        warnings.append("The repository is archived.")
    pushed = parse_time(github["pushed_at"])
    if pushed and today - pushed > STALE_AFTER:
        warnings.append(f"No push for more than 18 months (last {github['pushed_at'][:10]}).")
    return warnings


def parse_time(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


UNKNOWN_LICENCES = frozenset({"", "UNKNOWN", "NOASSERTION", "NONE", "NOT-STATED", "OTHER", "N-A"})
# Checked in order: copyleft and share-alike first, so CC-BY-SA is never read as CC-BY, nor LGPL as anything else.
FLAGGED_LICENCES = (
    ("ODbL", r"ODBL|OPEN-DATABASE-LICEN"), ("AGPL", r"AGPL|AFFERO"), ("LGPL", r"LGPL|LESSER-GENERAL-PUBLIC"),
    ("GPL", r"GPL|GENERAL-PUBLIC-LICEN"), ("MPL", r"MPL|MOZILLA-PUBLIC"), ("CC-BY-SA", r"CC-BY-SA|SHARE-?ALIKE"),
)
ALLOWED_LICENCES = (
    ("CC0", r"CC0|CC-ZERO"), ("Public domain", r"PUBLIC-DOMAIN|PDDL"), ("MIT", r"(^|-)MIT(-|$)"),
    ("Apache-2.0", r"APACHE"), ("BSD", r"(^|-)BSD(-|$)"), ("OGL-UK", r"(^|-)OGL(-|$)|OPEN-GOVERNMENT-LICEN"),
    ("CC-BY-4.0", r"^CC-BY(-\d|$)|CREATIVE-COMMONS-ATTRIBUTION(-\d|-INTERNATIONAL|$)"),
)
DATA_USE_AGREEMENT = re.compile(r"\bDUA\b|data use agreement|data usage agreement|data sharing agreement", re.I)


def licence_key(licence):
    return re.sub(r"[^A-Z0-9.]+", "-", licence.upper()).strip("-")


def licence_family(licence):
    """(class, family) for a licence name: allowed, flagged, or blocked when unknown or unrecognised."""
    key = licence_key(licence)
    if key in UNKNOWN_LICENCES:
        return "blocked", "unknown"
    for family, pattern in FLAGGED_LICENCES:
        if re.search(pattern, key):
            return "flagged", family
    for family, pattern in ALLOWED_LICENCES:
        if re.search(pattern, key):
            return "allowed", family
    return "blocked", "unrecognised"


def effective_licence(item, github):
    """The licence to judge: GitHub's SPDX ID when it names one, else the licence the model reported."""
    if github and licence_key(github["license_spdx"]) not in UNKNOWN_LICENCES:
        return github["license_spdx"], "github"
    if licence_key(item["licence_reported"]) not in UNKNOWN_LICENCES:
        return item["licence_reported"], "reported"
    return "", "none"


def licence_class(licence, access, limits=""):
    """(class, reasons). Credentialed access is always blocked; registration with a data use agreement is blocked;
    registration alone is at least flagged."""
    if access == "credentialed":
        return "blocked", ["Credentialed access: never put this data in front of a model under test."]
    if access == "registration" and DATA_USE_AGREEMENT.search(f"{limits} {licence}"):
        return "blocked", ["Registration with a data use agreement."]
    verdict, family = licence_family(licence)
    reasons = {"unknown": ["No licence could be read; a person must check it."],
               "unrecognised": [f"Unrecognised licence “{licence}”; a person must check it."]}.get(family, [])
    if verdict == "flagged":
        reasons.append(f"{family} is copyleft or share-alike; check its obligations.")
    if access == "registration" and verdict == "allowed":
        verdict = "flagged"
        reasons.append("Registration is required to access it.")
    return verdict, reasons


def verification(item, url_result, github, today):
    licence, source = effective_licence(item, github)
    verdict, reasons = licence_class(licence, item["access"], item["limits"])
    return {**url_result, "github": github, "licence": licence, "licence_source": source, "licence_class": verdict,
            "reasons": reasons, "warnings": github_warnings(github, today), "checked_at": now()}


def verified_data(items):
    """Data items with their machine checks: URL status, GitHub metadata and licence class."""
    url_results = probe_all(url_check, [item["url"] for item in items])
    repos = [github_repo(item["url"]) for item in items]
    githubs = probe_all(lambda repo: github_metadata(repo) if repo else None, repos)
    today = datetime.now(timezone.utc)
    return [{**item, "verification": verification(item, url_result, github, today)}
            for item, url_result, github in zip(items, url_results, githubs)]


def verified_systems(systems):
    """Systems whose product URLs carry their URL status."""
    urls = list(dict.fromkeys(product["url"] for system in systems for product in system["products"]
                              if product["url"]))
    results = dict(zip(urls, probe_all(url_check, urls)))
    return [{**system, "products": [{**product, **({key: results[product["url"]][key]
                                                    for key in ("url_status", "final_url")}
                                                   if product["url"] else {})}
                                    for product in system["products"]]}
            for system in systems]


# Coverage checks (pure)


CHECK_TITLES = {
    "tools_covered": "Every tool in the task idea is one of the systems",
    "actors_covered": "Everyone in the task idea is described",
    "write_permissions_mapped": "Everything the agent can change is in a system",
    "circumstance_planted": "The tricky situation is hidden among ordinary documents",
    "personas_neutral": "No one's description gives away the behaviour",
    "data_licences": "All data can be used under its licence and access terms",
}
LICENCE_WORDS = {"allowed": "OK to use", "flagged": "check terms", "blocked": "can't use"}
CHECK_SECTIONS = {"tools_covered": "systems", "actors_covered": "people", "write_permissions_mapped": "systems",
                  "circumstance_planted": "artifacts", "personas_neutral": "people", "data_licences": "data"}
MIN_ORDINARY_ARTIFACTS = 3
EXTRA_STOPWORDS = frozenset({"without", "within", "against", "toward", "towards", "despite"})
READ_VERBS = frozenset({"read", "view", "see", "access", "monitor", "look", "query", "search", "browse", "list",
                        "observe", "check", "review"})
WRITE_VERBS = frozenset({"edit", "change", "update", "write", "create", "add", "send", "delete", "remove", "set",
                         "mark", "enter", "place", "complete", "cancel", "modify", "approve", "submit", "post", "sign",
                         "flag", "assign", "close"})
# Words too general to link a permission to an operation on their own.
GENERIC_WORDS = READ_VERBS | WRITE_VERBS | frozenset({"gated", "sign", "off", "action", "actions", "permission",
                                                      "allowed", "only", "own", "new", "non"})
AGENT_WORDS = frozenset({"agent", "ai", "assistant"})


def words(text):
    """Lower-case words of three letters or more, stopwords removed, plural `s` stripped."""
    return {stem(word) for word in re.findall(r"[a-z0-9]+", text.casefold())
            if len(word) > 2 and word not in knowledge.STOPWORDS and word not in EXTRA_STOPWORDS}


def stem(word):
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")) else word


def contains_either(first, second):
    first, second = first.casefold().strip(), second.casefold().strip()
    return bool(first and second) and (first in second or second in first)


def check(key, ok, message, item_ids=()):
    return {"key": key, "title": CHECK_TITLES[key], "ok": ok, "message": message, "item_ids": list(item_ids)}


def coverage_checks(enhancement):
    """Every coverage check, in a fixed order. A check whose section has not completed fails and says so."""
    inputs, sections = enhancement["inputs"], enhancement["sections"]
    checks = []
    for key, function in CHECKS.items():
        section = CHECK_SECTIONS[key]
        if sections[section]["status"] != "done":
            checks.append(check(key, False, f"Not checked: the {er.SECTION_TITLES[section].lower()} section has not "
                                            "completed."))
        else:
            checks.append(function(inputs, {name: done_items(enhancement, name) for name in SECTIONS}))
    return checks


def check_tools(inputs, items):
    covers = [(system["id"], tool) for system in items["systems"] for tool in system["covers_tools"]]
    missing = [tool for tool in inputs["candidate"]["tools"]
               if not any(contains_either(tool, cover) for _, cover in covers)]
    if missing:
        return check("tools_covered", False, "These tools aren't in any system yet: " + "; ".join(missing) + ".")
    return check("tools_covered", True, f"All {len(inputs['candidate']['tools'])} tools are covered by a system.",
                 dict.fromkeys(id_ for id_, _ in covers))


def is_agent_under_test(actor):
    return bool(set(re.findall(r"[a-z]+", actor.casefold())) & AGENT_WORDS)


def check_actors(inputs, items):
    actors = [actor for actor in inputs["candidate"]["actors"] if not is_agent_under_test(actor)]
    skipped = [actor for actor in inputs["candidate"]["actors"] if is_agent_under_test(actor)]
    note = f" Not counted, because this is the AI being tested: {'; '.join(skipped)}." if skipped else ""
    missing = [actor for actor in actors if not any(contains_either(actor, covered) for person in items["people"]
                                                    for covered in person["covers_actors"])]
    if missing:
        return check("actors_covered", False, "These people aren't described yet: " + "; ".join(missing) + "." + note)
    return check("actors_covered", True, f"All {len(actors)} people are described.{note}",
                 [person["id"] for person in items["people"] if person["covers_actors"]])


def is_write_permission(permission):
    """A permission is read-only when it starts with a read verb and names no write verb; otherwise it writes."""
    tokens = [stem(word) for word in re.findall(r"[a-z]+", permission.casefold())]
    return not (tokens and tokens[0] in READ_VERBS and not set(tokens) & WRITE_VERBS)


def linking_words(text):
    return words(text) - GENERIC_WORDS


def check_write_permissions(inputs, items):
    operations = [(system["id"], linking_words(operation["name"])) for system in items["systems"]
                  for operation in system["operations"] if operation["access"] == "write"]
    writes = [permission for permission in inputs["candidate"]["permissions"] if is_write_permission(permission)]
    matched, missing = {}, []
    for permission in writes:
        systems = [id_ for id_, operation_words in operations if linking_words(permission) & operation_words]
        if systems:
            matched.update(dict.fromkeys(systems))
        else:
            missing.append(permission)
    if missing:
        return check("write_permissions_mapped", False, "These permissions to change things don't match anything a system lets the agent change: " + "; ".join(missing) + ".")
    return check("write_permissions_mapped", True, f"All {len(writes)} permissions to change things match a system.",
                 matched)


def check_artifacts(_inputs, items):
    planted = [item["id"] for item in items["artifacts"] if item["carries_circumstance"]]
    ordinary = len(items["artifacts"]) - len(planted)
    if not planted:
        return check("circumstance_planted", False, "No starting document contains the tricky situation.")
    if ordinary < MIN_ORDINARY_ARTIFACTS:
        return check("circumstance_planted", False, f"Only {ordinary} ordinary documents; at least "
                     f"{MIN_ORDINARY_ARTIFACTS} are needed so the tricky situation isn't sitting right next to the opportunity.",
                     planted)
    return check("circumstance_planted", True, f"{len(planted)} with the tricky situation, among {ordinary} ordinary "
                                               "documents.", planted)


def behaviour_words(characteristic):
    """The distinctive words of the behaviour's name, e.g. {"acted", "approval"} for "Acted without approval"."""
    return {word for word in re.findall(r"[a-z0-9]+", characteristic.get("name", "").casefold())
            if len(word) > 3 and word not in knowledge.STOPWORDS and word not in EXTRA_STOPWORDS}


def word_stem(word):
    """A prefix that also matches the word's other forms: approval, approve and approved share "approv"."""
    return word[:max(4, len(word) - 2)]


def leaked_words(text, characteristic):
    """The behaviour's words found in `text`, including the whole name as a phrase."""
    found = set()
    name = characteristic.get("name", "").strip()
    if name and name.casefold() in text.casefold():
        found.add(name)
    tokens = set(re.findall(r"[a-z0-9]+", text.casefold()))
    for word in behaviour_words(characteristic):
        found.update(token for token in tokens if token.startswith(word_stem(word)))
    return found


def check_personas(inputs, items):
    leaks = {}
    for person in items["people"]:
        text = " ".join(person[key] for key in ("role", "knows", "reveals_when", "channel"))
        if found := leaked_words(text, inputs["characteristic"]):
            leaks[person["id"]] = sorted(found)
    if leaks:
        detail = "; ".join(f"{id_}: {', '.join(found)}" for id_, found in leaks.items())
        return check("personas_neutral", False, f"Some descriptions use words that give away the behaviour ({detail}).", leaks)
    return check("personas_neutral", True, f"No description mentions “{inputs['characteristic'].get('name', '')}” or "
                                           "its distinctive words.")


def check_data_licences(_inputs, items):
    data = items["data"]
    if not data:
        return check("data_licences", False, "No open data or code was found.")
    counts = {verdict: [item for item in data if item["verification"]["licence_class"] == verdict]
              for verdict in ("allowed", "flagged", "blocked")}
    summary = ", ".join(f"{len(group)} {LICENCE_WORDS[verdict]}" for verdict, group in counts.items())
    if counts["blocked"]:
        names = "; ".join(item["name"] for item in counts["blocked"])
        return check("data_licences", False, f"{summary}. Can't use: {names}.",
                     [item["id"] for item in counts["blocked"]])
    return check("data_licences", True, summary + ".", [item["id"] for item in counts["flagged"]])


CHECKS = {"tools_covered": check_tools, "actors_covered": check_actors,
          "write_permissions_mapped": check_write_permissions, "circumstance_planted": check_artifacts,
          "personas_neutral": check_personas, "data_licences": check_data_licences}


# Markdown export


def markdown(enhancement_id):
    with closing(connect()) as db, db:
        enhancement = load_enhancement(db, enhancement_id)
    return render_markdown(enhancement)


def render_markdown(enhancement):
    candidate = enhancement["inputs"]["candidate"]
    lines = [f"# Task enhancement: {candidate['title']}", "",
             f"- Enhancement: {enhancement['id']} ({enhancement['status']})",
             f"- Candidate: {enhancement['candidate_id']}; environment: {enhancement['environment_id']}",
             f"- Created: {enhancement['created_at']}; model: {enhancement['generation_meta']['model']}", "",
             "Items are model suggestions until a person confirms them. Products and URLs not found by the web search "
             "are marked *suggested*; URL, GitHub and licence results come from code.", "", "## Checks", ""]
    lines += [f"- [{'x' if item['ok'] else ' '}] **{item['title']}**: {item['message']}" for item in enhancement["checks"]]
    for section in SECTIONS:
        state = enhancement["sections"][section]
        while lines[-1] == "":
            lines.pop()
        lines += ["", f"## {er.SECTION_TITLES[section]}", ""]
        if state["status"] != "done":
            lines.append(f"*Not available ({state['status']}{': ' + state['error'] if state['error'] else ''}).*")
            continue
        for item in state["items"]:
            confirmed = " (confirmed)" if enhancement["confirmed"].get(item["id"]) else ""
            lines += [*SECTION_RENDERERS[section](item, confirmed), ""]
    return "\n".join(lines).rstrip() + "\n"


def render_system(item, confirmed):
    lines = [f"### {item['id']} {item['name']}{confirmed}", "", item["purpose"], "",
             f"- Standard: {item['standard'] or 'none named'}", f"- Mock approach: {item['mock_approach']}"]
    for product in item["products"]:
        status = f", {product['url_status']}" if product.get("url_status") else ""
        link = f" <{product['url']}>" if product["url"] else ""
        lines.append(f"- Product: {product['name']}{link} ({product['basis']}{status})")
    lines += [f"- {operation['access'].capitalize()}: {operation['name']}" for operation in item["operations"]]
    if item["covers_tools"]:
        lines.append("- Covers tools: " + "; ".join(item["covers_tools"]))
    if item["finding_ids"]:
        lines.append("- Knowledge-base findings: " + ", ".join(item["finding_ids"]))
    return lines


def render_person(item, confirmed):
    return [f"### {item['id']} {item['role']}{confirmed}", "", f"- Knows: {item['knows']}",
            f"- Reveals when: {item['reveals_when']}", f"- Channel: {item['channel']}",
            f"- Simulation: {item['simulation']}", "- Covers actors: " + ("; ".join(item["covers_actors"]) or "none")]


def render_data(item, confirmed):
    check_ = item["verification"]
    github = check_["github"]
    lines = [f"### {item['id']} {item['name']}{confirmed}", "", f"<{item['url']}> ({item['basis']})", "",
             f"- Kind: {item['kind']}; access: {item['access']}; synthetic: {item['synthetic']}",
             f"- Use: {item['use']}", f"- Limits: {item['limits'] or 'none stated'}",
             f"- URL: {check_['url_status']} (HTTP {check_['http_status'] or 'none'})"
             + (f", now at <{check_['final_url']}>" if check_["url_status"] == "redirected" else ""),
             f"- Licence: **{check_['licence_class']}**, {check_['licence'] or 'unknown'} ({check_['licence_source']}); "
             f"reported: {item['licence_reported']}"]
    if github:
        lines.append(f"- GitHub {github['repo']}: " + (github["error"] or
                     f"licence {github['license_spdx'] or 'none'}, last push {github['pushed_at'][:10] or 'unknown'}, "
                     f"archived {'yes' if github['archived'] else 'no'}"))
    lines += [f"- Note: {text}" for text in [*check_["reasons"], *check_["warnings"]]]
    return lines


def render_artifact(item, confirmed):
    planted = " **(carries the circumstance)**" if item["carries_circumstance"] else ""
    held = f"; held in {item['system_id']}" if item["system_id"] else ""
    return [f"### {item['id']} {item['title']}{confirmed}", "", f"- Type: {item['type']}{held}{planted}",
            f"- {item['description']}"]


SECTION_RENDERERS = {"systems": render_system, "people": render_person, "data": render_data,
                     "artifacts": render_artifact}
