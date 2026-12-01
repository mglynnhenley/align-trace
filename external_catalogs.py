"""Pinned public catalog imports, separate from workspace submissions and taxonomy definitions."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent / 'taxonomy/alignment_incidents/external'


def canonical_url(url):
    parsed = urlsplit(url.strip())
    if parsed.scheme not in ('http','https') or not parsed.hostname:
        return ''
    host = parsed.hostname.lower().removeprefix('www.')
    path = parsed.path.rstrip('/')
    if host in ('arxiv.org','export.arxiv.org'):
        import re
        match = re.match(r'/(?:abs|pdf|html)/(.+?)(?:v\d+)?(?:\.pdf)?$', path)
        if match:
            host, path = 'arxiv.org', '/abs/'+match.group(1)
    return urlunsplit(('https',host,path,'',''))


@lru_cache(maxsize=1)
def bundle():
    path = ROOT/'imports.json'
    return json.loads(path.read_text()) if path.exists() else {'catalogs':[], 'sources':[], 'selection':[]}


def source(sid):
    return next((s for s in bundle()['sources'] if s['id']==sid),None)


def verify_pins():
    manifest=json.loads((ROOT/'source/manifest.json').read_text())
    for pin in manifest:
        raw=(ROOT/'source'/f"{pin['id']}.json").read_bytes()
        if hashlib.sha256(raw).hexdigest()!=pin['sha256']:
            raise ValueError('Catalog snapshot hash mismatch: '+pin['id'])
    return manifest
