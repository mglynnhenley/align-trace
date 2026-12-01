"""Read-only, versioned taxonomy and preloaded case annotations. No provider or database calls."""
import json
from functools import lru_cache
from pathlib import Path

# The single location of the pinned taxonomy data; other modules derive their paths from it.
ROOT = Path(__file__).resolve().parent / 'taxonomy' / 'alignment_incidents'

@lru_cache(maxsize=1)
def snapshot():
    taxonomy = json.loads((ROOT / 'taxonomy.json').read_text())
    cases = json.loads((ROOT / 'ui_cases.json').read_text())
    if cases['taxonomy_version'] != taxonomy['version']:
        raise ValueError('Preloaded cases and taxonomy versions differ')
    model = json.loads((ROOT / 'action_model.json').read_text())
    pilot = json.loads((ROOT / 'action_pilot.json').read_text())
    for term in taxonomy['terms']:
        term['analysis_layer'] = model['alignment_pattern_layers'].get(term['id'], term['dimension'])
    # The inherited vocabulary stays pinned; the new action model is versioned separately.
    all_cases = list(cases['cases'])
    for c in pilot['cases']:
        units = [u for u in pilot['records'] if u['case_id'] == c['case_id']]
        labels = [l for u in units for l in u['labels']]
        all_cases.append({**c, 'core_behaviours': labels, 'model_annotations': [], 'review_flags': [],
            'evidence_excerpt': '', 'scope_reason': 'Selected bounded actions; not an exhaustive reannotation of the source case.',
            'gap': '', 'automated_status': 'structural_pilot',
            'automation_note': 'Assistant-authored structural pilot using pinned catalog claims. Quotes are catalog wording, not original transcript quotations. Not independently validated.'})
    return {'taxonomy': taxonomy, **cases, 'cases': all_cases, 'action_model': model,
            'action_records': pilot['records'], 'action_pilot_status': pilot['review_status']}


def case_id(source_url):
    url = (source_url or '').split('#')[0].split('?')[0].rstrip('/')
    return next((c['case_id'] for c in snapshot()['cases'] if c['source_url'].rstrip('/') == url), None)
