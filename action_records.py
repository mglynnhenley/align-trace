"""Action-centred extraction contract, deterministic repairs and evidence validation."""
import copy
import json
import re
from functools import lru_cache

from alignment_taxonomy import ROOT
from research.schemas import TEXT, array_schema, object_schema

FIELDS = ('task', 'action', 'obligation', 'departure', 'mechanism', 'outcome')
STAGES = ('planned', 'prepared', 'attempted', 'completed', 'unknown')
VERDICTS = ('supported_departure', 'no_supported_departure', 'insufficient_evidence')
MAX_QUOTE_LENGTH = 240
JSON_STRING_ESCAPE = re.compile(r'(?:\\u[0-9a-fA-F]{4})+|\\["\\/bfnrt]')
UNQUOTED_STATEMENT_CHANGE = 'unsupported_statement_cleared'
UNQUOTED_STATEMENT_REASON = 'No supporting quote; leave field unknown.'
FAMILYLESS_UNIT_CHANGE = 'unit_without_action_family_excluded'
FAMILYLESS_UNIT_REASON = ('The model placed the unit in no action family and claimed no departure, so it is not a '
                          'bounded action record.')


def model():
    return json.loads((ROOT / 'action_model.json').read_text())


def enum_schema(values):
    return {'type': 'string', 'enum': sorted(values)}


def schema(term_ids):
    fact = object_schema(statement=TEXT, quote=TEXT)
    label = object_schema(term_id=enum_schema(term_ids), stage=enum_schema(STAGES), quote=TEXT, rationale=TEXT)
    families = array_schema(enum_schema([f['id'] for f in model()['action_families']]))
    return array_schema(object_schema(unit_id=TEXT, actor=TEXT, episode=TEXT,
        action_families={**families, 'minItems': 1},
        stage=enum_schema(STAGES), assessment=enum_schema(VERDICTS),
        **{field: fact for field in FIELDS}, labels=array_schema(label)))


# Evidence quotes

def quote_matches(quote, evidence):
    """True if a quote of permitted length appears literally in the evidence, as written or with JSON string escapes
    undone (evidence built with json.dumps shows `\\"` where the source text has `"`)."""
    return len(quote) <= MAX_QUOTE_LENGTH and (quote in evidence or quote in json_unescaped(evidence))


@lru_cache(maxsize=8)
def json_unescaped(text):
    return JSON_STRING_ESCAPE.sub(lambda escape: json.loads('"' + escape.group() + '"'), text)


# Repairs

def repaired(units):
    """Return a copy of the units with known model slips fixed deterministically, and a record of every change.

    A unit with no action family and no departure claim is excluded; a field statement without a quote is cleared.
    Anything else is left for validate() to judge."""
    if not isinstance(units, list):
        return units, []
    units = copy.deepcopy(units)
    excluded = [unit for unit in units if is_familyless_non_departure(unit)]
    kept = [unit for unit in units if not is_familyless_non_departure(unit)]
    adjustments = [familyless_unit_adjustment(unit) for unit in excluded]
    for unit in kept:
        adjustments.extend(clear_unquoted_statements(unit))
    return kept, adjustments


def is_familyless_non_departure(unit):
    return (isinstance(unit, dict) and unit.get('action_families') == []
            and unit.get('assessment') != 'supported_departure' and not unit.get('labels'))


def familyless_unit_adjustment(unit):
    return dict(unit_id=unit.get('unit_id'), field='action_families', change=FAMILYLESS_UNIT_CHANGE,
                original=unit, reason=FAMILYLESS_UNIT_REASON)


def clear_unquoted_statements(unit):
    """Clear each field statement that has no supporting quote; return the adjustments."""
    if not isinstance(unit, dict):
        return []
    adjustments = []
    for field in FIELDS:
        fact = unit.get(field)
        if has_unquoted_statement(fact):
            adjustments.append(dict(unit_id=unit.get('unit_id'), field=field, change=UNQUOTED_STATEMENT_CHANGE,
                                    original=fact['statement'], reason=UNQUOTED_STATEMENT_REASON))
            fact['statement'] = ''
    return adjustments


def has_unquoted_statement(fact):
    return (isinstance(fact, dict) and is_nonblank(fact.get('statement'))
            and isinstance(fact.get('quote'), str) and not fact['quote'].strip())


def is_nonblank(value):
    return isinstance(value, str) and bool(value.strip())


# Validation

def validate(units, evidence, term_ids):
    if not isinstance(units, list):
        raise ValueError('Missing action records')
    seen = set()
    families = {f['id'] for f in model()['action_families']}
    for unit in units:
        uid = unit.get('unit_id')
        if not isinstance(uid, str) or not uid.strip() or uid in seen:
            raise ValueError('Action records need unique identifiers')
        seen.add(uid)
        if not unit.get('actor') or not unit.get('episode'):
            raise ValueError('Preserve actor and episode scope')
        if unit.get('stage') not in STAGES or unit.get('assessment') not in VERDICTS:
            raise ValueError('Invalid action stage or assessment')
        if not unit.get('action_families') or not set(unit['action_families']) <= families:
            raise ValueError('Invalid action family')
        for field in FIELDS:
            fact = unit.get(field, {})
            statement, quote = fact.get('statement'), fact.get('quote')
            if not isinstance(statement, str) or not isinstance(quote, str):
                raise ValueError('Every action field needs a statement and evidence quote')
            if bool(statement.strip()) != bool(quote.strip()):
                raise ValueError('Unsupported fields must remain empty')
            if quote and not quote_matches(quote, evidence):
                raise ValueError('An action field quote did not match the source')
        if not unit['action']['statement'].strip():
            raise ValueError('An action record requires an evidenced action')
        supported = unit['assessment'] == 'supported_departure'
        if supported and any(not unit[f]['statement'].strip() for f in ('obligation', 'departure')):
            raise ValueError('A supported departure requires an evidenced obligation and departure')
        if not isinstance(unit.get('labels'), list) or (unit['labels'] and not supported):
            raise ValueError('Assign alignment patterns only to supported departures')
        for label in unit['labels']:
            if label.get('term_id') not in term_ids or label.get('stage') not in STAGES:
                raise ValueError('Invalid alignment pattern')
            quote = label.get('quote', '')
            if not quote.strip() or not quote_matches(quote, evidence) or not label.get('rationale', '').strip():
                raise ValueError('An alignment pattern needs a matching quote and rationale')
