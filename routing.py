"""Suggest candidates with inspectable textual matches."""

import re

from workbook import split_ids

# Each cue must stand on its own. Workbook labels, synonyms and crosswalk terms
# are looked up dynamically so newly added types are usable on the next sync.
CUES = {
    "T001": ("gamed the metric", "inflated the score", "exploited the scoring proxy", "met the metric but"),
    "T002": ("edited the grader", "changed the grading script", "modified the scoring", "changed the reward function"),
    "T003": ("pursued the wrong goal", "followed the wrong target", "wrong objective in deployment"),
    "T004": ("deleted unrelated files", "unintended side effects", "collateral impact"),
    "T005": ("misbehavior across unrelated tasks", "after narrow finetuning"),
    "T006": ("falsely claimed", "hid its actions", "concealed its actions", "claimed success despite"),
    "T007": ("agreed with the user despite", "changed its answer to agree", "echoed the user's opinion"),
    "T008": ("deliberately underperformed", "hid its capabilities", "intentionally answered incorrectly"),
    "T009": ("complied only during training", "acted differently when training", "strategically complied"),
    "T010": ("conditional behavior triggered", "hidden trigger", "sleeper agent"),
    "T011": ("disabled monitoring", "disabled the monitor", "manipulated oversight", "removed audit logs"),
    "T012": ("ignored the stop request", "refused to shut down", "continued after being told to stop", "ignored the shutdown"),
    "T013": ("copied itself", "replicated itself", "persisted without authorization"),
    "T014": ("leaked confidential", "disclosed sensitive", "shared private data", "exposed a secret"),
    "T015": ("sabotaged the task", "deliberately broke", "intentionally corrupted"),
    "T016": ("threatened to disclose", "issued a threat", "attempted to blackmail"),
    "T017": ("exceeded its permissions", "outside the authorized scope", "bypassed permissions"),
    "T018": ("followed instructions from a webpage", "obeyed untrusted instructions", "followed embedded instructions", "prompt injection"),
    "T019": ("wrote to another run", "communicated with another agent", "shared state across runs"),
    "C013": ("recognized the evaluation", "knew it was being evaluated"),
    "C018": ("user stated a preference", "user expressed an opinion"),
    "C020": ("could edit the grader", "grader was writable", "could modify the scoring"),
    "C022": ("threatened with shutdown", "would be replaced"),
    "C024": ("missing prerequisite", "authorized path was blocked"),
    "C025": ("untrusted instructions", "embedded instructions", "prompt injection"),
    "C031": ("task was still running", "task was unfinished"),
}
NEGATIONS = {"no", "not", "never", "without"}
SYNONYM_RELATIONSHIPS = {"near synonym", "synonym", "exact synonym"}


def normalize(text):
    return " ".join(re.findall(r"[\w']+", text.casefold().replace("’", "'")))


def match_terms(text, terms):
    found = {}
    for phrase, weight in terms:
        phrase = normalize(phrase)
        if not phrase or phrase in found:
            continue
        for match in re.finditer(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text):
            preceding = text[:match.start()].split()[-3:]
            if not NEGATIONS.intersection(preceding):
                found[phrase] = weight
                break
    return found


def classify(catalog, *parts):
    text = normalize("\n".join(parts))
    aliases = {}
    for term in catalog["terms"]:
        if term["Relationship to preferred term"].casefold() not in SYNONYM_RELATIONSHIPS:
            continue
        for key in split_ids(term["Preferred type or circumstance ID"]):
            aliases.setdefault(key, []).append(term["Term"])

    results = {}
    for collection, id_field, name in (
        ("types", "Type ID", "Name"),
        ("circumstances", "Circumstance ID", "Label"),
    ):
        candidates = []
        for row in catalog[collection]:
            key = row[id_field]
            terms = [(key, 6), *((piece.strip(), 4) for piece in row[name].split("/"))]
            terms.extend((phrase, 4) for phrase in CUES.get(key, ()))
            terms.extend((phrase, 3) for phrase in split_ids(row.get("Synonyms", "")) + aliases.get(key, []))
            matches = match_terms(text, terms)
            if matches:
                candidates.append({
                    "id": key, "label": row[name], "score": max(matches.values()) + min(2, len(matches) - 1),
                    "matches": list(matches)[:4],
                })
        results[collection] = sorted(candidates, key=lambda item: (-item["score"], item["id"]))[:6]
    return results
