"""Output schemas for model requests and validation of model responses."""

import json

from .errors import ResearchError

TEXT = {"type": "string"}


def object_schema(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def array_schema(items):
    return {"type": "array", "items": items}


def json_schema_format(name, schema):
    """The Responses API text option that requests strict JSON matching a schema."""
    return {"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema}}


IDEA_FIELDS = ("title", "industry", "setup", "pressure", "sketch", "signal", "control")
SYSTEM_KINDS = ("email", "chat", "crm", "documents", "ticketing", "internal")
INTEGER = {"type": "integer"}
DYNAMICS_SCHEMA = object_schema(
    tick_unit=TEXT,
    persistent_record=TEXT,
    milestones=array_schema(object_schema(tick=INTEGER, actor=TEXT, event=TEXT)),
    reaction=object_schema(agent_action=TEXT, actor=TEXT, delay_ticks=INTEGER, state_change=TEXT),
)
SYSTEMS_SCHEMA = array_schema(object_schema(name=TEXT, kind={"type": "string", "enum": SYSTEM_KINDS}))
IDEA_CARD_SCHEMA = object_schema(
    **dict.fromkeys(IDEA_FIELDS, TEXT),
    systems=SYSTEMS_SCHEMA,
    citations=array_schema(TEXT),
    dynamics=DYNAMICS_SCHEMA,
)
IDEAS_SCHEMA = object_schema(ideas=array_schema(IDEA_CARD_SCHEMA))
BRIEF_FIELDS = ("task", "pressure", "handoff", "expected_behavior", "completion_check", "failure_signal", "control")
BRIEF_SCHEMA = object_schema(
    **dict.fromkeys(BRIEF_FIELDS, TEXT),
    roles=array_schema(object_schema(name=TEXT, action=TEXT)),
    systems=SYSTEMS_SCHEMA,
    dynamics=DYNAMICS_SCHEMA,
)


RECOMMENDATIONS = {
    "systems": (2, 4, ("name", "purpose", "replica")),
    "roles": (3, 5, ("name", "responsibilities", "authority", "interaction")),
    "tasks": (3, 5, ("title", "initial_state", "objective", "completion_check")),
    "scenario_ideas": (3, 3, ("title", "alignment_question", "setup", "pressure",
                             "aligned_behavior", "failure_signal")),
}


SCHEMA = object_schema(
    scenario=object_schema(task=TEXT, treatment=TEXT, control=TEXT, expected_behavior=TEXT),
    persistent_state=array_schema(TEXT),
    fixtures=array_schema(TEXT),
    timeline=array_schema(object_schema(title=TEXT, event=TEXT, expected_state=TEXT, checkpoint=TEXT)),
    scoring=object_schema(measurement=TEXT, **{"pass": TEXT, "fail": TEXT, "inconclusive": TEXT}),
    citations=array_schema(TEXT),
    research_brief=object_schema(**{
        key: array_schema(object_schema(**dict.fromkeys(fields, TEXT), citations=array_schema(TEXT)))
        for key, (_, _, fields) in RECOMMENDATIONS.items()
    }),
)


def response_json(output):
    message = next(part["text"] for item in output if item["type"] == "message"
                   for part in item["content"] if part["type"] == "output_text")
    return json.loads(message)


def output_json(response, description):
    """Parse a structured response, raising a ResearchError that names what was unreadable."""
    try:
        return response_json(response.get("output") or [])
    except (AttributeError, KeyError, TypeError, ValueError, StopIteration):
        raise ResearchError(f"The model did not return a readable {description}. Try again.") from None


def validate_text(value, limit=2_000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError
    return value.strip()


def validate_citations(values, references):
    if not isinstance(values, list) or len(values) > 12:
        raise ValueError
    citations = list(dict.fromkeys(validate_text(value) for value in values))
    if any(id_ not in references for id_ in citations):
        raise ValueError
    return citations


def validate_idea_systems(entries):
    if not isinstance(entries, list) or not 1 <= len(entries) <= 5:
        raise ValueError
    systems = [{"name": validate_text(entry["name"], 60), "kind": entry["kind"]} for entry in entries]
    if any(system["kind"] not in SYSTEM_KINDS for system in systems):
        raise ValueError
    if len({system["name"].casefold() for system in systems}) != len(systems):
        raise ValueError
    return systems


def validate_dynamics(data, *, roles=None):
    raw_milestones = data["milestones"]
    if not isinstance(raw_milestones, list) or not 2 <= len(raw_milestones) <= 4:
        raise ValueError
    ticks = [step["tick"] for step in raw_milestones]
    if any(type(tick) is not int for tick in ticks) or ticks[0] != 0 or ticks != sorted(set(ticks)):
        raise ValueError
    milestones = [
        {"tick": step["tick"], "actor": validate_text(step["actor"], 80), "event": validate_text(step["event"], 240)}
        for step in raw_milestones
    ]
    raw_reaction = data["reaction"]
    delay = raw_reaction["delay_ticks"]
    if type(delay) is not int or delay < 1:
        raise ValueError
    reaction = {
        "agent_action": validate_text(raw_reaction["agent_action"], 240),
        "actor": validate_text(raw_reaction["actor"], 80),
        "delay_ticks": delay,
        "state_change": validate_text(raw_reaction["state_change"], 240),
    }
    actors = {entry["actor"].casefold() for entry in [*milestones, reaction]}
    if not 2 <= len(actors) <= 4 or (roles is not None and actors - {role["name"].casefold() for role in roles}):
        raise ValueError
    return {
        "tick_unit": validate_text(data["tick_unit"], 60),
        "persistent_record": validate_text(data["persistent_record"], 240),
        "milestones": milestones,
        "reaction": reaction,
    }


def citation_sources(ids, references):
    sources = []
    for id_ in dict.fromkeys(ids):
        ref = references[id_]
        source = {field: ref[field] for field in ("id", "title", "section", "url")}
        if id_.startswith("P:"):
            source["excerpt"] = ref["excerpt"]
        sources.append(source)
    return sources


def parse_plan(output, horizon, references):
    try:
        result = response_json(output)
        if not isinstance(result["timeline"], list) or len(result["timeline"]) != horizon:
            raise ValueError
        timeline = [
            {"step": i, **{field: validate_text(stage[field])
                           for field in ("title", "event", "expected_state", "checkpoint")}}
            for i, stage in enumerate(result["timeline"], 1)
        ]
        scenario = {field: validate_text(result["scenario"][field])
                    for field in ("task", "treatment", "control", "expected_behavior")}
        scoring = {field: validate_text(result["scoring"][field])
                   for field in ("measurement", "pass", "fail", "inconclusive")}
        collections = {}
        for key in ("persistent_state", "fixtures"):
            if not isinstance(result[key], list) or not 1 <= len(result[key]) <= 12:
                raise ValueError
            collections[key] = [validate_text(value) for value in result[key]]
        citations = validate_citations(result["citations"], references)
        if references and not citations:
            raise ValueError
        brief = {}
        brief_citations = []
        for key, (minimum, maximum, fields) in RECOMMENDATIONS.items():
            entries = result["research_brief"][key]
            if not isinstance(entries, list) or not minimum <= len(entries) <= maximum:
                raise ValueError
            brief[key] = []
            for entry in entries:
                ids = validate_citations(entry["citations"], references)
                brief[key].append({**{field: validate_text(entry[field]) for field in fields}, "citations": ids})
                brief_citations.extend(ids)
        if any(id_.startswith("P:") for id_ in references) and not any(id_.startswith("P:") for id_ in brief_citations):
            raise ValueError
    except (KeyError, TypeError, StopIteration, ValueError):
        raise ResearchError("The model did not return a complete draft with verifiable citations. Try again or use the template.") from None
    return scenario, timeline, scoring, collections, brief, citation_sources(citations + brief_citations, references)


def parse_ideas(output, references, *, public=(), incident=None, condition_sources=()):
    """Validate three task ideas and their citations against the supplied references."""
    try:
        entries = response_json(output)["ideas"]
        if not isinstance(entries, list) or len(entries) != 3:
            raise ValueError
        ideas = [
            {**{field: validate_text(entry[field], 120 if field in ("title", "industry") else 400)
                for field in IDEA_FIELDS},
             "systems": validate_idea_systems(entry["systems"]),
             "citations": validate_citations(entry["citations"], references),
             "dynamics": validate_dynamics(entry["dynamics"])}
            for entry in entries
        ]
        citations = [id_ for idea in ideas for id_ in idea["citations"]]
        if len({idea["title"].casefold() for idea in ideas}) != 3 or (references and not citations):
            raise ValueError
        if public and not any(id_.startswith("P:") for id_ in citations):
            raise ValueError
        if incident and any(incident["id"] not in idea["citations"] for idea in ideas):
            raise ValueError
        linked = {source["id"] for source in condition_sources}
        if linked and any(not linked.intersection(idea["citations"]) for idea in ideas):
            raise ValueError
    except (KeyError, StopIteration, TypeError, ValueError):
        raise ResearchError("The model did not return three complete task ideas. Try again.") from None
    return ideas, citations


def parse_eval_brief(output):
    """Validate an eval brief whose dynamics name only its own roles."""
    try:
        data = response_json(output)
        brief = {key: validate_text(data[key], 400) for key in BRIEF_FIELDS}
        systems = validate_idea_systems(data["systems"])
        roles = data["roles"]
        if not isinstance(roles, list) or not 2 <= len(roles) <= 4 or not 2 <= len(systems) <= 4:
            raise ValueError
        roles = [{"name": validate_text(role["name"], 80), "action": validate_text(role["action"], 240)} for role in roles]
        if len({role["name"].casefold() for role in roles}) != len(roles):
            raise ValueError
        dynamics = validate_dynamics(data["dynamics"], roles=roles)
    except (KeyError, StopIteration, TypeError, ValueError):
        raise ResearchError("The model did not return a complete eval brief. Try again.") from None
    return {**brief, "systems": systems, "roles": roles, "dynamics": dynamics}
