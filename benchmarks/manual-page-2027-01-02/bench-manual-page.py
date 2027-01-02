"""Read-page latency against exact local ASGI route and temporary fictional SQLite.

No listener, external requests, real organization/contact/source URL, or worker.
"""
import asyncio
import hashlib
import json
import logging
import os
import platform
import random
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / 'orpaq-jan2-verified-export' / 'backend'
IDENTITY = {
    'app/api/v1/routes.py':'73f1de99fcae1004d3fed4eb7ca8bfa2a8b99743',
    'app/services/database.py':'df78ae041e88c5a2cee7b1abc29b039b13c4b5d8',
    'app/main.py':'daf196caacec36e2c28edaebd4eaf08d62807efe',
}
def sha(data):
    return hashlib.sha256(data).hexdigest()
def git_blob(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()
for f, expected in IDENTITY.items():
    assert git_blob((SOURCE/f).read_bytes()) == expected
assert set(os.environ) <= {'PATH','HOME','LC_ALL','PYTHONDONTWRITEBYTECODE','PYTHONNOUSERSITE','TMPDIR','PWD'}, sorted(os.environ)
logging.disable(logging.CRITICAL)

# Local ASGI transport uses no network socket. Explicitly refuse connect/bind,
# name resolution and process execution, while permitting asyncio's local IPC.
blocked = []
def guard(event, args):
    if event in {'socket.connect','socket.bind','socket.getaddrinfo','socket.gethostbyname',
                 'socket.gethostbyaddr','subprocess.Popen','os.system','os.posix_spawn',
                 'os.exec','os.fork','os.forkpty'}:
        blocked.append(event)
        raise RuntimeError('Forbidden network/process action in read-page benchmark')
sys.addaudithook(guard)

size_values = [100,1000,5000,10000]
limit=100
seed=0x7b83a21
warmups=8
warm_repeats=40
reopen_repeats=12

def fixture(n):
    rows=[]
    for i in range(n):
        stamp=(datetime(2026,1,1,tzinfo=timezone.utc)+timedelta(seconds=i//37)).isoformat()
        uid=str(UUID(int=(n<<32)+i+1))
        payload={
            'name':f'Fictional review record {i:05d}',
            'location':'Synthetic region',
            'category':'fixture',
            # Deliberately no actual or synthetic network URL; just a length-
            # representative placeholder in the stored read-response shape.
            'source_url':f'FICTIONAL_REFERENCE_NOT_A_URL_{i:05d}_REVIEW_RECORD',
            'observed_on':'2026-01-01',
            'observation':'Fictional observation used solely to exercise a local read-page response. '*2,
            'proposed_service':'Hypothetical fictional workflow improvement, not a real proposal.',
            'benefit_hypothesis':'Fictional unmeasured hypothesis for a read-only benchmark.',
            'contact_page_url':None,
            'reviewed_public_business_record':True,
        }
        rev=1+i%4
        identity=json.dumps([f'fictional review record {i:05d}','synthetic region'])
        rows.append((uid,identity,json.dumps(payload,sort_keys=True,ensure_ascii=False),stamp,rev))
    expected=[{**json.loads(r[2]),'id':r[0],'created_at':r[3],'revision':r[4],'status':'needs_review'} for r in sorted(rows,key=lambda r:(r[3],r[0]), reverse=True)]
    return rows,expected

def quantile(x,p):
    import math
    return sorted(x)[math.ceil(p*len(x))-1]
def report(x):
    return {'p50_ms':quantile(x,.5),'p95_ms':quantile(x,.95),'min_ms':min(x),'max_ms':max(x)}

def page_expected(expected, begin):
    page=expected[begin:begin+limit]
    return {'total':len(expected),'candidates':page,'next_cursor':page[-1]['id'] if begin+limit<len(expected) else None}

def fingerprint(conn):
    rows=[tuple(r) for r in conn.execute('SELECT id,identity,record_json,created_at,revision FROM manual_research_candidates ORDER BY id')]
    counts={table:conn.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in ('businesses','analyses','leads','pipeline_requests','pipeline_runs')}
    assert all(v==0 for v in counts.values())
    return {'manual_rows':len(rows),'manual_sha256':sha(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()),'nonmanual_counts':counts}

async def main():
    results=[]
    with tempfile.TemporaryDirectory(prefix='fictional-orpaq-read-page-',dir=ROOT) as folder:
        scratch=Path(folder).resolve()
        home=scratch/'home';home.mkdir()
        cwd=scratch/'cwd';cwd.mkdir()
        os.environ['HOME']=str(home)
        os.environ['SQLITE_PATH']=str(scratch/'initial-fixture.sqlite')
        os.chdir(cwd)
        sys.path.insert(0,str(SOURCE))
        import fastapi,httpx,pydantic
        from app.main import app
        from app.services import database as database_module
        db=database_module.db
        assert database_module.DB_PATH==Path(os.environ['SQLITE_PATH'])
        # ASGITransport does not run app lifespan. Only db.init/close and the
        # local manual GET endpoint are used; no worker or other route invoked.
        transport=httpx.ASGITransport(app=app,client=('127.0.0.1',50000))
        async with httpx.AsyncClient(transport=transport,base_url='http://127.0.0.1:8000',trust_env=False) as client:
            for n in size_values:
                dest=scratch/f'fixture-{n}.sqlite'
                assert dest.resolve().is_relative_to(scratch)
                database_module.DB_PATH=dest
                db.init()
                rows,expected=fixture(n)
                shuffled=list(rows);random.Random(seed^n).shuffle(shuffled)
                db.conn.executemany('INSERT INTO manual_research_candidates (id,identity,record_json,created_at,revision) VALUES (?,?,?,?,?)',shuffled)
                db.conn.commit()
                before=fingerprint(db.conn)
                assert before['manual_rows']==n

                async def get(begin):
                    params={} if begin==0 else {'cursor':expected[begin-1]['id']}
                    t=time.perf_counter_ns()
                    response=await client.get('/api/v1/research-candidates',params=params,headers={'origin':'http://127.0.0.1:3001'})
                    payload=response.json()
                    elapsed=(time.perf_counter_ns()-t)/1e6
                    assert response.status_code==200
                    wanted=page_expected(expected,begin)
                    assert payload==wanted, (n,begin,'page mismatch')
                    assert len({r['id'] for r in payload['candidates']})==len(payload['candidates'])
                    return elapsed,payload

                # Independent complete traversal verifies ordering, uniqueness,
                # cursor and tail before timing; not included in measured calls.
                traversal=[]
                begin=0
                while True:
                    _,page=await get(begin)
                    traversal.extend(page['candidates'])
                    if page['next_cursor'] is None: break
                    begin+=len(page['candidates'])
                assert traversal==expected and len({r['id'] for r in traversal})==n
                cases=[('first',0),('end-empty',n)] if n==100 else [('first',0),('next',100),('tail',n-limit)]
                warm={name:[] for name,_ in cases};reopened={name:[] for name,_ in cases}
                rng=random.Random(seed^n^0x31f8)
                for trial in range(warmups+warm_repeats):
                    order=list(cases);rng.shuffle(order)
                    for name, begin in order:
                        elapsed,_=await get(begin)
                        if trial>=warmups:warm[name].append(elapsed)

                # Reopen the existing fixture DB before each measured first
                # GET. OS caches are NOT flushed. Record initialization time
                # separately; no app process startup or actual cold disk.
                for trial in range(reopen_repeats):
                    order=list(cases);rng.shuffle(order)
                    for name,begin in order:
                        db.close()
                        t=time.perf_counter_ns();db.init();init_ms=(time.perf_counter_ns()-t)/1e6
                        elapsed,_=await get(begin)
                        reopened[name].append({'init_ms':init_ms,'page_ms':elapsed})
                final=fingerprint(db.conn)
                assert before==final
                db.close()
                results.append({'size':n,'row_json_bytes':{'min':min(len(r[2].encode()) for r in rows),'max':max(len(r[2].encode()) for r in rows)},'verified_traversal':len(traversal),'logical_before':before,'logical_after':final,'cells':[
                    {'case':name,'start':begin,'result_count':len(page_expected(expected,begin)['candidates']),
                     'warm':{'summary':report(warm[name]),'raw_ms':warm[name]},
                     'reopened_first':{'page_summary':report([r['page_ms'] for r in reopened[name]]),'init_summary':report([r['init_ms'] for r in reopened[name]]),'samples':reopened[name]}}
                    for name,begin in cases]})
        assert not blocked, blocked
        assert not list(home.iterdir()) and not list(cwd.iterdir())
        environment={'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'fastapi':fastapi.__version__,'httpx':httpx.__version__,'pydantic':pydantic.__version__,'platform':platform.system(),'release':platform.release(),'machine':platform.machine()}
        try:
            environment['cpu']=next(l.split(':',1)[1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name'))
        except (OSError, StopIteration):
            environment['cpu']='unreported'
        os.chdir(ROOT)
    out={'tested_head':'8166479bc1ccd260df62993a0e6596f787cdcc7a','source_blobs':IDENTITY,'environment':environment,'utc':datetime.now(timezone.utc).isoformat(),
         'method':{'fictional':True,'seed':hex(seed),'page_size':limit,'sizes':size_values,'warmup_per_cell':warmups,'warm_measurements_per_cell':warm_repeats,'reopened_first_measurements_per_cell':reopen_repeats,'quantile':'nearest rank','timed':'in-process GET through actual FastAPI ASGITransport plus JSON decode; validation outside timer','reopen':'separate db.init and first page read, OS cache NOT flushed; no process startup','fixture':'direct SQLite rows, no contact or source URLs, not create-route validation','guard':'zero network/process attempts; no app lifespan or unrelated endpoint','filter':'none in existing API contract'},
         'results':results}
    with (ROOT/'measurements.json').open('x',encoding='utf-8') as f:json.dump(out,f,ensure_ascii=False,indent=2);f.write('\n')
    for size in results:
        for c in size['cells']:
            print(size['size'],c['case'],c['result_count'],*(f'{d[k]:.3f}' for d in [c['warm']['summary'],c['reopened_first']['page_summary'],c['reopened_first']['init_summary']] for k in ['p50_ms','p95_ms']),sep='\t')
    print('Verified all pages and logical row fingerprints; forbidden network/process attempts: 0.')

if __name__=='__main__':
    asyncio.run(main())
