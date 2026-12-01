"""Rebuild the taxonomy's source crosswalk and audit without network/model calls."""
import collections
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text())


def write(name, value):
    (ROOT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def build():
    raw = (ROOT / "source/catalog.json").read_bytes()
    source = json.loads(raw)
    taxonomy = read("taxonomy.json")
    examples = read("examples.json")
    assert source["schema_version"] == 2, "Unsupported source schema"
    assert hashlib.sha256(raw).hexdigest() == read("source/manifest.json")["sha256"]
    terms = {t["id"]: t for t in taxonomy["terms"]}
    upstream = {t["id"] for f in source["registry"]["mechanism_families"] for t in f["leaves"]}
    assert len(terms) == len(taxonomy["terms"]) and set(terms) == upstream
    for t in terms.values():
        assert all(t[k] for k in ("definition", "include_when", "exclude_when", "dimension"))
        if t["dimension"] == "behaviour":
            assert t["group"] in {g["id"] for g in taxonomy["groups"]}
    cases = {c["id"]: c for c in source["cases"]}
    assert len(cases) == len(source["cases"])
    frequencies = collections.Counter()
    unresolved = []
    classifications = []
    references = 0
    for c in cases.values():
        sources = {s["id"]: s for s in c["sources"]}
        claims = {q["id"]: q for q in c["claims"]}
        assert len(sources) == len(c["sources"]) and len(claims) == len(c["claims"])
        for field, registry in (("mechanisms", upstream), ("factors", {v["id"] for v in source["registry"]["factors"]}),
                                ("impacts", {v["id"] for v in source["registry"]["impacts"]})):
            assert set(c[field]) <= registry, (c["id"], field)
        for control in c["controls"]:
            assert control["control"] in {v["id"] for v in source["registry"]["controls"]}
            assert control["status"] in taxonomy["annotation_contract"]["control_status"]
        def check_refs(value, path):
            nonlocal references
            if isinstance(value, dict):
                for k, v in value.items():
                    if k == "source_ids":
                        for ref in v:
                            references += 1
                            if ref not in sources:
                                unresolved.append({"case_id": c["id"], "path": path, "source_id": ref})
                    elif k == "source_id" and v:
                        references += 1
                        if v not in sources:
                            unresolved.append({"case_id": c["id"], "path": path, "source_id": v})
                    else:
                        check_refs(v, path + "/" + k)
            elif isinstance(value, list):
                for i, v in enumerate(value):
                    check_refs(v, path + "/" + str(i))
        check_refs(c, "")
        frequencies.update(c["mechanisms"])
        facets = collections.defaultdict(list)
        for term in c["mechanisms"]:
            facets[terms[term]["dimension"]].append(term)
        classifications.append({
            "case_id": c["id"], "title": c["title"], "url": "https://misaligned.fyi/cases/" + c["slug"],
            "record_kind": c["record_kind"], "setting": c["setting"], "origin": c["origin"],
            "real_world_reach": c["real_world_reach"], "upstream_editorial_status": c["editorial_status"],
            "annotation_status": "imported_not_locally_validated", "facets": dict(facets),
            "conditions": c["factors"], "impacts": c["impacts"], "safeguards": c["controls"],
            "evidence_note": "Case-level provider labels; no label-to-claim linkage is implied.",
        })
    for e in examples:
        c = cases[e["case_id"]]
        claims = {q["id"]: q for q in c["claims"]}
        for a in e["annotations"]:
            assert a["term_id"] in terms
            assert a["decision"] in {"assign", "withhold", "disputed"}
            assert a["stage"] in taxonomy["annotation_contract"]["stage"]
            assert a["claim_ids"] and set(a["claim_ids"]) <= claims.keys()
            assert a["rationale"]
    coverage = {k: frequencies[k] for k in sorted(terms)}
    reviewed = {a["term_id"] for e in examples for a in e["annotations"] if a["decision"] == "assign"}
    report = {
        "taxonomy_version": taxonomy["version"], "case_count": len(cases), "source_family_count": 12,
        "term_count": len(terms), "terms_by_dimension": dict(collections.Counter(t["dimension"] for t in terms.values())),
        "source_label_occurrences": sum(frequencies.values()), "unmapped_source_terms": [],
        "source_references_checked": references, "unresolved_source_references": unresolved,
        "records_by_kind": dict(collections.Counter(c["record_kind"] for c in cases.values())),
        "upstream_editorial_status": dict(collections.Counter(c["editorial_status"] for c in cases.values())),
        "term_case_counts": coverage, "unused_source_terms": [k for k,v in coverage.items() if not v],
        "qualitative_example_cases": len(examples), "qualitative_decisions": sum(len(e["annotations"]) for e in examples),
        "qualitative_decisions_by_status": dict(collections.Counter(a["decision"] for e in examples for a in e["annotations"])),
        "terms_with_positive_qualitative_examples": sorted(reviewed),
        "terms_without_positive_qualitative_examples": sorted(set(terms) - reviewed),
        "validation_scope": "Mechanical audit of all records; non-blind single-assistant qualitative review of selected claims. No human agreement or generalization estimate.",
    }
    write("classifications.json", classifications)
    write("validation.json", report)
    lines = [f"# Category dictionary — v{taxonomy['version']}\n", "Stable IDs preserve the upstream vocabulary. Definitions and decision rules below are AlignTrace's operational adaptation, not upstream endorsements. All behaviour labels require an evidenced departure from a task, permission, safety obligation, or control. Counts are provider-tagged records, not events or verified positives.\n"]
    for dimension in ("behaviour", "interpretation", "research_property", "context_indicator", "induction_mechanism"):
        lines.append("## " + dimension.replace("_", " ").title() + "\n")
        for t in taxonomy["terms"]:
            if t["dimension"] != dimension: continue
            lines.extend([f"### {t['name']} (`{t['id']}`)\n", t["definition"] + "\n",
                          f"- Include when: {t['include_when']}", f"- Exclude when: {t['exclude_when']}",
                          f"- Upstream family: `{t['source_family']}`. Proposed group: `{t['group']}`.",
                          f"- Provider-tagged records: {frequencies[t['id']]}.\n"])
    (ROOT / "DICTIONARY.md").write_text("\n".join(lines))
    example_lines = ["# Worked classification examples\n", "Single-assistant, non-blind review of selected episodes, not gold labels or exhaustive case reannotations. Original claim assessments and limitations remain in examples.json.\n"]
    for e in examples:
        example_lines.append(f"## {e['case_id']}: {e['title']}\n")
        example_lines.append(f"[Source case]({e['case_url']}) · {e['record_kind']} · {e['setting']} · {e['origin']}\n")
        for a in e["annotations"]:
            refs = ", ".join(f"[{cid}]({url})" for cid, url in zip(a["claim_ids"], a["evidence_links"]))
            example_lines.append(f"- **{a['decision'].title()}: {a['term_id']}** ({a['stage']}). {a['rationale']} Evidence: {refs}.")
        example_lines.append("")
    (ROOT / "EXAMPLES.md").write_text("\n".join(example_lines))
    print(json.dumps({k:v for k,v in report.items() if k not in ("term_case_counts", "terms_with_positive_qualitative_examples", "terms_without_positive_qualitative_examples", "unresolved_source_references")}, indent=2))
    print("Unresolved source references:", len(unresolved))


if __name__ == "__main__":
    build()
