"""Normalize pinned catalogs, flag shared reporting, and optionally extract a selected batch.

Run from repository root with PYTHONPATH=. and provider environment loaded for --analyze-limit.
Rebuilding does not fetch the network. Original source labels and severity are never model answers.
"""
import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing, contextmanager, nullcontext
from itertools import islice
from pathlib import Path

import alignment_taxonomy
import external_catalogs
import research.cassette
import research.client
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


def run(db_path,limit=0,workers=3,analyze_all=False,fallback_model=None,max_consecutive_failures=5):
    """Rebuild imports.json, analyzing the selection first if asked. Returns the analysis tally, or None."""
    catalogs,records=normalize()
    store.DB=Path(db_path).resolve()
    selected=select_all(records) if analyze_all else select(records,limit)
    previous=external_catalogs.bundle()
    sync_records(records,{s['id']:s for s in previous['sources']})
    tally=None
    if limit or analyze_all:
        states={r['id']:r['status'] for r in records}
        tally=analyze_selected(selected,states,workers,fallback_model,max_consecutive_failures)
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
    return tally


def sync_records(records,prior):
    """Carry saved progress onto freshly normalized records and write them all to the database."""
    # Stable source IDs + evidence hashes make repeated imports resumable and idempotent.
    with closing(store.connect()) as db,db:
        db.execute(taxonomy_sources.TABLE)
        for record in records:
            sid=record['id']; row=db.execute('SELECT data FROM taxonomy_sources WHERE id=?',(sid,)).fetchone()
            saved=json.loads(row['data']) if row else prior.get(sid)
            if saved and saved.get('evidence_sha256')==record['evidence_sha256']:
                record.update({k:saved[k] for k in ('status','result','error','model','declined_by','taxonomy_version','action_model_version','import_adjustments') if k in saved})
            release_abandoned_claim(record)
            db.execute('INSERT OR REPLACE INTO taxonomy_sources VALUES (?,?)',(sid,json.dumps(record)))


def release_abandoned_claim(record):
    """Return a source left mid-analysis to the queue.

    A run holds the database lock for its whole life (see exclusive_run), so when a run starts no other
    importer can be analyzing anything: an `analyzing` row was claimed by a process that died. Without
    this it would wait out taxonomy_sources.ANALYSIS_LEASE_SECONDS and fail as "already being analyzed".
    """
    if record['status']=='analyzing':
        record['status']='saved'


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


class CircuitBreaker:
    """Opens after `threshold` consecutive transport failures, a sign the provider is down (0 never opens)."""

    def __init__(self,threshold):
        self.threshold=threshold
        self.consecutive_failures=0

    def record(self,transport_failure):
        self.consecutive_failures=self.consecutive_failures+1 if transport_failure else 0

    @property
    def open(self):
        return 0<self.threshold<=self.consecutive_failures


def analyze_selected(selected,states,workers,fallback_model,max_consecutive_failures=5):
    """Analyze the selection with at most `workers` calls in flight, stopping new work if the provider looks down.

    Returns a Counter of outcomes, with `not_started` for work left when the circuit breaker opened.
    """
    calls=list(analysis_calls(selected,states,fallback_model))
    tally=Counter(skipped=len(selected)-len(calls))
    queue=iter(calls); breaker=CircuitBreaker(max_consecutive_failures); in_flight={}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        def submit(count):
            for sid,options in islice(queue,count):
                in_flight[pool.submit(taxonomy_sources.generate,sid,**options)]=(sid,time.time())
        submit(workers)
        while in_flight:
            done,_=wait(in_flight,return_when=FIRST_COMPLETED)
            for future in done:
                sid,submitted_at=in_flight.pop(future)
                outcome,transport_failure=report_outcome(sid,future,submitted_at)
                tally[outcome]+=1
                breaker.record(transport_failure)
            if not breaker.open:
                submit(workers-len(in_flight))
    tally['not_started']=sum(1 for _ in queue)
    print('ANALYSIS',' '.join(f'{key}={tally[key]}' for key in OUTCOMES),flush=True)
    return tally


OUTCOMES=('analyzed','declined','error','skipped','not_started')


def report_outcome(sid,future,submitted_at):
    """Print one analysis result. Returns its outcome and whether it was a provider transport failure."""
    try:
        source=future.result()
    except Exception as exc:
        print(sid,'error',type(exc).__name__,str(exc),flush=True)
        return 'error',False
    outcome=classify(source,submitted_at)
    transport_failure=outcome=='error' and research.client.is_transient_failure(source.get('error',''))
    units=len((source.get('result') or {}).get('units',[]))
    print(sid,outcome,units,source.get('model',''),source.get('error','')[:120],flush=True)
    return outcome,transport_failure


def classify(source,submitted_at):
    """generate() returns a source analyzed before this call unchanged; report that as skipped, not analyzed."""
    if source['status']=='analyzed' and source.get('started',0)<submitted_at:
        return 'skipped'
    return source['status']


@contextmanager
def exclusive_run(db_path):
    """Hold an exclusive lock beside the database for the whole run, so one importer owns it and the cassette."""
    database=Path(db_path).resolve(); lock_path=database.with_name(database.name+'.lock')
    lock_path.parent.mkdir(parents=True,exist_ok=True)
    with lock_path.open('w') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f'Another import is already using {db_path} (lock: {lock_path}). Wait for it to finish.') from None
        yield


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
    parser.add_argument('--max-consecutive-failures',type=int,default=5,help='Stop submitting work after N provider transport failures in a row (0 never stops).')
    parser.add_argument('--cassette',default='.context/external-catalogs-cassette.jsonl',help='Where model calls are recorded.')
    args=parser.parse_args()
    with exclusive_run(args.db),recording(args.cassette):
        tally=run(args.db,args.analyze_limit,args.workers,args.all,args.fallback_model,args.max_consecutive_failures)
    if tally and tally['not_started']:
        sys.exit(f"Stopped after {args.max_consecutive_failures} provider failures in a row; {tally['not_started']} records were not started. "
                 'Progress is saved. Resume by re-running the same command.')
