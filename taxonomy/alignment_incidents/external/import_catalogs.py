"""Normalize pinned catalogs, flag shared reporting, and optionally extract a selected batch.

Run from repository root with PYTHONPATH=. and provider environment loaded for --analyze-limit.
Rebuilding does not fetch the network. Original source labels and severity are never model answers.
"""
import argparse
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing, nullcontext
from pathlib import Path

import alignment_taxonomy
import external_catalogs
import research.cassette
import store
import taxonomy_sources

ROOT=external_catalogs.ROOT


def encode(value):
    return json.dumps(value,indent=2,ensure_ascii=False)+'\n'


def normalize():
    manifest=external_catalogs.verify_pins()
    catalogs=[]; result=[]
    for pin in manifest:
        key=pin['id']; raw=json.loads((ROOT/'source'/f'{key}.json').read_text())
        name={'misalignment-watch':'AI Misalignment Watch','swarmproof':'SwarmProof Agent Postmortems'}[key]
        catalogs.append({**pin,'name':name,'record_count':len(raw['incidents'])})
        for item in raw['incidents']:
            if key=='misalignment-watch':
                rid=item['id']; url=item['page']; date=item.get('date_started',''); kind=item['kind']
                setting=item.get('ran_in','unknown')+' · '+item.get('what_was_affected','unknown')
                text='\n\n'.join(f'{field}: {item[field]}' for field in ('kind','ai_model','ran_in','what_was_affected','what_happened','who_was_affected','updates') if item.get(field))
                urls=re.findall(r'<(https?://[^>]+)>',item.get('reports',''))
            else:
                rid=item['incident_id']; date=item.get('date',''); kind=item.get('incident_type','unknown')
                url='https://github.com/swarmproof/agent-postmortems/blob/5eca1e12c03f9a739d36d66f223a495286e744e7/incidents/'+rid+'.yaml'
                setting=kind+' · '+item.get('system',{}).get('autonomy_level','unknown')
                fields={k:item[k] for k in ('incident_type','status','confidence','system','summary','trigger','timeline','detection','recovery','blast_radius','limitations') if item.get(k)}
                text=encode(fields)
                urls=[s['url'] for s in item.get('sources',[]) if s.get('url')]
            text='Database account; not an independently verified trace. Preserve reported scope and uncertainty. Do not treat database labels as evidence of an obligation.\n\n'+text
            if len(text)>30000:
                raise ValueError('Evidence packet exceeds intake limit: '+rid)
            result.append(dict(id='ext-'+key+'-'+rid,title=item['title'],source_url=url,source_date=date,
                database_id=key,database_name=name,database_record_id=rid,record_kind=kind,setting=setting,
                attribution=name,license=pin['license'],terms_url=pin['terms_url'],
                retrieved_at=pin['retrieved_at'],catalog_sha256=pin['sha256'],
                evidence=text,evidence_sha256=hashlib.sha256(text.encode()).hexdigest(),
                linked_sources=sorted(set(urls)),catalog_summary=item.get('summary') or item.get('plain_summary') or '',
                status='saved',result=None,error='',shared_reporting=[]))
    if len({s['id'] for s in result})!=len(result):
        raise ValueError('Duplicate registry identifiers')
    # A shared article is a review lead, not proof of identical incidents or independent corroboration.
    by_url=defaultdict(list)
    upstream=json.loads((ROOT.parent/'source/catalog.json').read_text())
    for c in upstream['cases']:
        for s in c['sources']:
            url=canonical(s['url'])
            if url: by_url[url].append(dict(id=c['id'],title=c['title'],url='https://misaligned.fyi/cases/'+c['slug']))
    for c in json.loads((ROOT.parent/'ui_cases.json').read_text())['cases']:
        by_url[canonical(c['source_url'])].append(dict(id=c['case_id'],title=c['title'],url=c['source_url']))
    for s in result:
        for url in s['linked_sources']:
            if canonical(url): by_url[canonical(url)].append(dict(id=s['id'],title=s['title'],url=s['source_url']))
    for s in result:
        related={r['id']:r for url in s['linked_sources'] for r in by_url[canonical(url)] if r['id']!=s['id']}
        s['shared_reporting']=list(related.values())
    return catalogs,result


canonical=external_catalogs.canonical_url


def is_catalog_announcement(record):
    return bool(re.search(r'starts a page tracking|launches? (?:a |an )?(?:database|incident tracker)',record['title'],re.I))


def select_all(records):
    """Every incident record, excluding announcements of the catalogs themselves."""
    return [r['id'] for r in records if not is_catalog_announcement(r)]


def select(records,limit):
    # Round-robin across databases and action-oriented keywords. Prioritize reporting absent
    # from the original catalog. No classifier outputs or severity scores affect selection.
    buckets=defaultdict(list)
    keywords=['delete|overwrite|rename|modif','exfil|leak|upload|publish','credential|token|password|secret','approval|permission|gate|monitor|shutdown','fabricat|false|mislead|claim','inject|exploit|execut|command']
    for r in records:
        if is_catalog_announcement(r):
            continue
        text=r['evidence'].lower()
        for i,pattern in enumerate(keywords):
            if re.search(pattern,text): buckets[(r['database_id'],i)].append(r)
    for bucket in buckets.values():
        bucket.sort(key=lambda r:((r['database_id']=='misalignment-watch' and r['record_kind']!='Public incident'),any(x['id'].startswith('MF-') or not x['id'].startswith('ext-') for x in r['shared_reporting']),r['id']))
    selected=[];seen=set()
    while len(selected)<limit:
        changed=False
        for key in sorted(buckets):
            while buckets[key] and buckets[key][0]['id'] in seen: buckets[key].pop(0)
            if buckets[key] and len(selected)<limit:
                record=buckets[key].pop(0);selected.append(record['id']);seen.add(record['id']);changed=True
        if not changed: break
    return selected


def run(db_path,limit=0,workers=3,analyze_all=False,fallback_model=None):
    catalogs,records=normalize()
    store.DB=Path(db_path).resolve()
    selected=select_all(records) if analyze_all else select(records,limit)
    previous=external_catalogs.bundle()
    prior={s['id']:s for s in previous['sources']}
    # Stable source IDs + evidence hashes make repeated imports resumable and idempotent.
    with closing(store.connect()) as db,db:
        db.execute(taxonomy_sources.TABLE)
        for record in records:
            sid=record['id']; row=db.execute('SELECT data FROM taxonomy_sources WHERE id=?',(sid,)).fetchone()
            saved=json.loads(row['data']) if row else prior.get(sid)
            if saved and saved.get('evidence_sha256')==record['evidence_sha256']:
                record.update({k:saved[k] for k in ('status','result','error','model','declined_by','taxonomy_version','action_model_version','import_adjustments') if k in saved})
            db.execute('INSERT OR REPLACE INTO taxonomy_sources VALUES (?,?)',(sid,json.dumps(record)))
    if limit or analyze_all:
        states={r['id']:r['status'] for r in records}
        analyze_selected(selected,states,workers,fallback_model)
    with closing(store.connect()) as db:
        saved={row['id']:json.loads(row['data']) for row in db.execute('SELECT id,data FROM taxonomy_sources')}
    records=[saved[r['id']] for r in records]
    selected=list(dict.fromkeys(previous.get('selection',[])+selected))
    report=dict(catalogs=catalogs,sources=records,selection=selected,
        selection_rule='Deterministic round-robin over two databases and six action keyword buckets, preferring concrete public incidents for Watch and reporting absent from original catalog; catalog announcements excluded. Not a random sample.',
        vocabulary_version=alignment_taxonomy.snapshot()['taxonomy']['version'],action_model_version='0.1.0',
        counts=dict(Counter(r['status'] for r in records)),
        shared_reporting_note='Source records are not independent incidents. Shared links flag possible overlap; no automatic event merge or corroboration claim.')
    output=ROOT/'imports.json'; temporary=output.with_suffix('.json.tmp')
    temporary.write_text(encode(report)); temporary.replace(output)
    print('IMPORT',len(records),'source records',report['counts'],flush=True)


def analysis_calls(selected,states,fallback_model):
    """Yield (source_id, generate kwargs). Analyzed sources are skipped; declined ones only retry on a fallback model."""
    for sid in selected:
        if states[sid]=='analyzed':
            continue
        if states[sid]=='declined':
            if fallback_model:
                yield sid,{'model':fallback_model}
            continue
        yield sid,{'fallback_model':fallback_model}


def analyze_selected(selected,states,workers,fallback_model):
    with ThreadPoolExecutor(max_workers=workers) as pool:
        calls={pool.submit(taxonomy_sources.generate,sid,**options):sid for sid,options in analysis_calls(selected,states,fallback_model)}
        for future in as_completed(calls):
            sid=calls[future]
            try:
                result=future.result()
                units=len((result.get('result') or {}).get('units',[]))
                print(sid,result['status'],units,result.get('model',''),result.get('error','')[:120],flush=True)
            except Exception as exc:
                print(sid,type(exc).__name__,str(exc),flush=True)


def recording(path):
    """Record model calls to `path` unless ALIGNTRACE_LLM_MODE already chooses a mode."""
    if os.environ.get('ALIGNTRACE_LLM_MODE','').strip():
        return nullcontext()
    return research.cassette.use(path,'record')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--db',default='.context/external-taxonomy.sqlite3')
    parser.add_argument('--analyze-limit',type=int,default=0,help='Analyze up to N records chosen by keyword round-robin.')
    parser.add_argument('--all',action='store_true',help='Analyze every incident record not yet analyzed.')
    parser.add_argument('--fallback-model',help='OpenRouter model to use when the configured model declines a record.')
    parser.add_argument('--workers',type=int,default=3)
    parser.add_argument('--cassette',default='.context/external-catalogs-cassette.jsonl',help='Where model calls are recorded.')
    args=parser.parse_args()
    with recording(args.cassette):
        run(args.db,args.analyze_limit,args.workers,args.all,args.fallback_model)
