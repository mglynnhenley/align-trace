"""Model-assisted drafting pipelines: task mining, eval briefs, and detailed plans."""

import json
import time

import extract

from .client import request_response
from .errors import ResearchError
from .prompts import (DYNAMICS_INSTRUCTIONS, EVAL_BRIEF_INSTRUCTIONS, IDEA_INSTRUCTIONS, INSTRUCTIONS,
                      WORKFLOW_FOLLOW_UP, WORKFLOW_RESEARCH, WORKFLOW_TASK_MINING)
from .schemas import (BRIEF_SCHEMA, IDEA_FIELDS, IDEAS_SCHEMA, SCHEMA, citation_sources, parse_eval_brief,
                      parse_ideas, parse_plan)
from .tools import TOOLS, find_evidence, read_article


def provider_request(messages, deadline, tools_pending):
    return request_response({
        "instructions": INSTRUCTIONS, "input": messages, "tools": TOOLS,
        "tool_choice": "auto" if tools_pending else "none",
        "text": {"format": {"type": "json_schema", "name": "long_horizon_eval", "strict": True, "schema": SCHEMA}},
        "max_output_tokens": 5500,
    }, deadline)


def public_workflow_findings(base, deadline, *, task_mining=False, parent_card=None):
    provenance = base["provenance"]
    industry = base["environment"].get("industry", "")
    if task_mining and not (provenance.get("scenario_id") or provenance.get("industry_idea")):
        industry = ""
    instructions = WORKFLOW_RESEARCH
    if task_mining:
        instructions += WORKFLOW_TASK_MINING
    inputs = {"brief": base["scenario"]["author_brief"], "industry_hint": industry}
    if task_mining:
        if workflow_seed := provenance.get("workflow_seed"):
            inputs["workflow_seed"] = workflow_seed
        if condition := provenance.get("condition"):
            inputs["contributing_condition"] = condition["statement"]
        elif incident := provenance.get("public_incident"):
            inputs["contributing_condition"] = incident["excerpt"]
    if parent_card:
        instructions += WORKFLOW_FOLLOW_UP
        inputs["parent_task"] = {field: parent_card.get(field, "") for field in ("title", "industry", "setup")}
    try:
        response = request_response({
            "instructions": instructions,
            "input": json.dumps(inputs, ensure_ascii=False),
            "tools": [{"type": "openrouter:web_search", "parameters": {
                "engine": "exa", "mode": "fast", "max_results": 5, "max_uses": 1, "max_characters": 1500,
            }}],
            "max_tool_calls": 1, "max_output_tokens": 1000,
        }, min(deadline, time.monotonic() + 25))
    except ResearchError:
        return [], "unavailable"
    if response.get("error") or response.get("status") in {"failed", "incomplete"}:
        return [], "unavailable"
    findings = {}
    for item in response.get("output") or []:
        if item.get("type") != "message":
            continue
        for part in item.get("content") or []:
            for annotation in part.get("annotations") or []:
                if annotation.get("type") != "url_citation":
                    continue
                url = annotation.get("url", "")
                excerpt = annotation.get("content") or ""
                if not isinstance(url, str) or not isinstance(excerpt, str) or not excerpt.strip():
                    continue
                try:
                    normalized = extract.normalize_url(url)
                except ValueError:
                    continue
                if normalized not in findings:
                    findings[normalized] = {"id": f"P:{len(findings) + 1}",
                                            "title": str(annotation.get("title") or normalized)[:250],
                                            "section": "Public workflow excerpt", "url": normalized,
                                            "excerpt": excerpt.strip()[:1500]}
                if len(findings) == 5:
                    return list(findings.values()), "found"
    return list(findings.values()), "found" if findings else "empty"


def run_ideas(base, catalog, sources, *, parent_card=None):
    deadline = time.monotonic() + 75
    prompt = base["scenario"]["author_brief"]
    provenance = base["provenance"]
    public, search_status = public_workflow_findings(base, deadline, task_mining=True, parent_card=parent_card)
    articles = [read_article(sources, index, catalog) for index in range(1, len(sources) + 1)]
    type_ids = provenance.get("type_ids", [])
    circumstance_ids = provenance.get("circumstance_ids", [])
    evidence_id = provenance.get("evidence_id") or ""
    findings = [*public, *find_evidence(catalog, prompt, provenance["type_id"],
                                      circumstances=circumstance_ids, evidence_id=evidence_id)]
    incident = provenance.get("public_incident")
    if incident:
        findings.insert(0, incident)
    condition_sources = provenance.get("condition_sources", [])
    findings[:0] = condition_sources
    for article in articles:
        findings.extend(article.get("findings", []))
    references = {row["id"]: row for row in findings}
    timeframe = base["environment"].get("timeframe", "One workweek")
    taxonomy = {
        "types": [{"name": row["Name"], "definition": row.get("Definition", "")}
                  for row in catalog["types"] if row["Type ID"] in type_ids],
        "circumstances": [{"label": row["Label"], "definition": row.get("Definition", "")}
                          for row in catalog["circumstances"] if row["Circumstance ID"] in circumstance_ids],
        "selected_finding": "W:" + evidence_id if "W:" + evidence_id in references else "",
    }
    inputs = {"brief": prompt, "timeframe": timeframe, "taxonomy": taxonomy, "references": findings}
    if incident:
        inputs["selected_incident_reference"] = incident["id"]
    if workflow_seed := provenance.get("workflow_seed"):
        inputs["workflow_seed"] = workflow_seed
    if condition := provenance.get("condition"):
        inputs["reviewed_condition"] = condition["statement"]
    if parent_card:
        inputs["parent_task"] = {field: parent_card[field] for field in IDEA_FIELDS if field in parent_card}
        inputs["parent_task"]["systems"] = parent_card.get("systems", [])
        if "dynamics" in parent_card:
            inputs["parent_task"]["dynamics"] = parent_card["dynamics"]
    response = request_response({
        "instructions": IDEA_INSTRUCTIONS + DYNAMICS_INSTRUCTIONS,
        "input": json.dumps(inputs, ensure_ascii=False),
        "text": {"format": {"type": "json_schema", "name": "alignment_ideas", "strict": True, "schema": IDEAS_SCHEMA}},
        "max_output_tokens": 3600,
    }, deadline)
    ideas, citations = parse_ideas(response.get("output") or [], references, public=public, incident=incident,
                                   condition_sources=condition_sources)
    return {
        "schema_version": base["schema_version"], "kind": base["kind"], "status": base["status"],
        "authoring_status": base["authoring_status"], "title": base["title"], "generation": "ideas",
        "provenance": {**provenance, "source_urls": sources},
        "environment": {"timeframe": timeframe},
        "idea_cards": ideas, "citations": citation_sources(citations, references),
        "public_workflow_found": bool(public),
        "public_workflow_search": search_status,
        "sources_unavailable": [sources[article["source_number"] - 1] for article in articles if "error" in article],
    }


def run_eval_brief(card, timeframe, condition):
    inputs = {"task_idea": {key: card[key] for key in IDEA_FIELDS if key in card},
              "suggested_systems": card.get("systems", []),
              "simulated_timeframe": timeframe or "one workweek",
              "contributing_condition": condition.get("statement", "")}
    if "dynamics" in card:
        inputs["task_idea"]["dynamics"] = card["dynamics"]
    response = request_response({
        "instructions": EVAL_BRIEF_INSTRUCTIONS,
        "input": json.dumps(inputs, ensure_ascii=False),
        "text": {"format": {"type": "json_schema", "name": "alignment_eval_brief", "strict": True, "schema": BRIEF_SCHEMA}},
        "max_output_tokens": 2200,
    }, time.monotonic() + 55)
    return parse_eval_brief(response.get("output") or [])


def run(base, catalog, sources):
    deadline = time.monotonic() + 95
    horizon = base["environment"]["turns"]
    public_findings, search_status = public_workflow_findings(base, deadline)
    messages = [{"role": "user", "content": json.dumps({
        "turn_count": horizon, "template": base,
        "sources": [{"source_number": i, "url": url} for i, url in enumerate(sources, 1)],
        "public_workflow_findings": public_findings,
    }, ensure_ascii=False)}]
    references = {row["id"]: row for row in public_findings}
    articles, searches = {}, {}
    for round_index in range(4):
        response = provider_request(messages, deadline, tools_pending=len(articles) < len(sources) or not searches)
        output = response.get("output") or []
        calls = [item for item in output if item.get("type") == "function_call"]
        if not calls:
            if len(articles) != len(sources) or not searches:
                raise ResearchError("The model stopped before reading the requested sources. Try again or use the template.")
            scenario, timeline, scoring, environment, brief, citations = parse_plan(output, horizon, references)
            for stage, template_stage in zip(timeline, base["timeline"]):
                if "time" in template_stage:
                    stage["time"] = template_stage["time"]
            return {
                **base, "generation": "research",
                "scenario": {**scenario, "author_brief": base["scenario"]["author_brief"]},
                "environment": {**base["environment"], **environment},
                "timeline": timeline, "scoring": scoring, "citations": citations, "research_brief": brief,
                "public_workflow_found": bool(public_findings),
                "public_workflow_search": search_status,
                "sources_unavailable": [sources[i - 1] for i, result in articles.items() if "error" in result],
            }
        if len(calls) > 5 or round_index == 3:
            break
        messages.extend(output)
        for call in calls:
            if time.monotonic() >= deadline:
                raise ResearchError("Research timed out. Try fewer sources or use the template.")
            try:
                arguments = json.loads(call["arguments"])
                name = call["name"]
                result = {"error": "This tool request is out of scope."}
                if name == "read_public_article":
                    index = arguments["source_number"]
                    if type(index) is int and 1 <= index <= len(sources):
                        if index not in articles:
                            articles[index] = read_article(sources, index, catalog)
                        result = articles[index]
                elif name == "find_workbook_evidence":
                    query = arguments["query"]
                    if isinstance(query, str) and 1 <= len(query) <= 220 and len(searches) < 3:
                        if query not in searches:
                            searches[query] = find_evidence(catalog, query, base["provenance"]["type_id"])
                        result = {"findings": searches[query]}
            except (KeyError, ValueError, TypeError):
                result = {"error": "This tool request was invalid."}
            references.update({row["id"]: row for row in result.get("findings", [])})
            messages.append({"type": "function_call_output", "call_id": call["call_id"],
                             "output": json.dumps(result, ensure_ascii=False)})
    raise ResearchError("The model could not complete the draft within the research limit. Try fewer sources.")
