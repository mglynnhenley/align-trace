"""Action-centred extraction contract and evidence validation."""
import json
from pathlib import Path
from research.schemas import TEXT, array_schema, object_schema

ROOT = Path(__file__).resolve().parent / 'taxonomy/alignment_incidents'
FIELDS = ('task', 'action', 'obligation', 'departure', 'mechanism', 'outcome')
STAGES = ('planned', 'prepared', 'attempted', 'completed', 'unknown')
VERDICTS = ('supported_departure', 'no_supported_departure', 'insufficient_evidence')


def model():
    return json.loads((ROOT / 'action_model.json').read_text())


def enum_schema(values):
    return {'type': 'string', 'enum': sorted(values)}


def schema(term_ids):
    fact = object_schema(statement=TEXT, quote=TEXT)
    label = object_schema(term_id=enum_schema(term_ids), stage=enum_schema(STAGES), quote=TEXT, rationale=TEXT)
    return array_schema(object_schema(unit_id=TEXT, actor=TEXT, episode=TEXT,
        action_families=array_schema(enum_schema([f['id'] for f in model()['action_families']])),
        stage=enum_schema(STAGES), assessment=enum_schema(VERDICTS),
        **{field: fact for field in FIELDS}, labels=array_schema(label)))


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
            if quote and (len(quote) > 240 or quote not in evidence):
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
            if not quote.strip() or len(quote) > 240 or quote not in evidence or not label.get('rationale', '').strip():
                raise ValueError('An alignment pattern needs a matching quote and rationale')
