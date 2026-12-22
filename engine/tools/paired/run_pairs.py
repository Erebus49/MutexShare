"""Two independent, sequential fresh commands per case and scenario. No reference data."""
from pathlib import Path
import argparse, concurrent.futures as cf, csv, json, os, queue, threading, time, subprocess
import hashlib, re, sys, traceback
from collections import Counter
from tempfile import TemporaryDirectory
from plan import prepare
ROOT=Path(__file__).resolve().parents[2]
SYS=Path('/sys/devices/system/cpu')
CASES=ROOT/'cases/case'
LIB=ROOT/'cases/lib/gscl45nm.lib'
DRIVERS={'old':ROOT/'tools/paired/old.sh','new':ROOT/'run.sh'}
MODES=['arrival','guard','native','flex']
AREAS={k:float(x) for k,x in re.findall(rb'(?m)^cell \((\w+)\) \{\s+(?:cell_footprint\s*:[^;]+;\s+)?area : ([\d.]+);',LIB.read_bytes())}
assert __debug__ and os.getuid() and len(AREAS)>20
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,data):
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,separators=(',',':'))+'\n')
    tmp.replace(p)
def node(i):return int((SYS/f'cpu{i}/topology/physical_package_id').read_text())
def freq(i,k):return int((SYS/f'cpufreq/policy{i}'/k).read_text())
def digest():
    paths=[Path(n) for n in ['env.sh','run.sh','tools/large_policy.py','tests/vectors.py','local/bin/yosys',
        'deps/usr/bin/yosys-abc','deps/usr/bin/sta','deps/usr/bin/iverilog','deps/usr/bin/vvp',
        'build/mutex_share.so','build/large_arith.so','cases/lib/gscl45nm.lib']]
    for pat in ['src/*','tools/submission/*.py','tools/paired/*.py','tools/paired/old.sh']:
        paths+=sorted(Path('.').glob(pat))
    return {str(p):sha(p) for p in paths if p.is_file()}
def checkmap(w,r,sc):
    log=(w/'synth.log').read_text()
    assert all('Executing '+i+' pass' in log for i in ('PROC','SYNTH','TECHMAP','ABC'))
    command=(w/'run.ys').read_text()
    assert ('mutex_' in command)==(r['mode']!='base')
    if r['mode']=='arrival':assert 'Arrival route:' in log
    if r['mode']=='flex':assert 'Adaptive route:' in log
    if r['mode'] in ('native','guard'):assert 'Executing MUTEX_SHARE pass' in log
    assert 'Executing SHARE pass' in log and 'Executing OPT_SHARE pass' in log
    net=(w/'net.v').read_bytes()
    counts=Counter(re.findall(rb'^  (\S+) \S+ \($',net,re.M))
    assert counts and counts.keys()<=AREAS.keys()
    assert sum(counts.values())==int(re.findall(r'Number of cells:\s+(\d+)',log)[-1])
    assert abs(sum(AREAS[k]*n for k,n in counts.items())-r['area'])<.001
    if sc=='sdc':
        assert 'read_sdc tc.sdc' in (w/'sta.tcl').read_text()
        tt=read(w/'timing.json')
        assert abs(sum(min(0,z[1]) for z in tt.values())-r['tns'])<=.001+abs(r['tns'])*2e-6
        assert abs(min(z[1] for z in tt.values())-r['worst_slack'])<=.00001
    else:
        assert not (w/'tc.sdc').exists() and 'tns' not in r and not (w/'sta.log').exists()
    v=re.search(r'mutex_share tc: regions=(\d+) rewritten=(\d+) moved=(\d+) cross=(\d+) groups=(\d+)',log)
    if r['mode'] in ('guard','native'): assert v is not None
    flow={f:sha(w/f) for f in ['run.ys','map.abc']+(['sta.tcl','abc.constr'] if sc=='sdc' else [])}
    return dict(r,cells=sum(counts.values()),net=hashlib.sha256(net).hexdigest(),rtl=sha(w/'candidate.v'),
                steps=flow,sharing=None if v is None else list(map(int,v.groups())))
def execute(n,sc,g,app,dest):
    cmd=['taskset','-c',','.join(map(str,g)),str(DRIVERS[app]),'--rtl',str(CASES/n/'tc.v'),
         '--lib',str(LIB),'--out',str(dest)]
    if sc=='sdc':cmd+=['--sdc',str(CASES/n/'tc.sdc')]
    ts=time.time()
    t=time.monotonic()
    r=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,timeout=480)
    wall=time.monotonic()-t
    if r.returncode:raise RuntimeError((app,n,sc,r.stderr[-1400:],r.stdout[-340:]))
    return ts,wall
def pair(job,sc,leading,g):
    n=job['case']
    out=base/sc/n
    order=[leading,'old' if leading=='new' else 'new']
    with TemporaryDirectory(dir=base/'scratch') as tmp:
        td=Path(tmp)
        # Both programs start before any checking or reading of the pair's results.
        times={app:execute(n,sc,g,app,td/app) for app in order}
        results={}
        for app in order:
            dest=td/app
            rec=read(dest/'decision.json')
            ts,wall=times[app]
            assert rec['case']==n and rec['scenario']==sc and rec['simulation']=='PASS'
            assert rec['cpus']==sorted(g) and not rec.get('archived_base',False)
            if app=='new': assert rec['policy']=='v5_pareto' and not (dest/'work/base').exists()
            assert 0<rec['selection_s']<=rec['with_simulation_s']<=wall
            rows=rec['measurements']
            assert list(rows)==(MODES if app=='new' else ['base'])
            for m,r in rows.items():
                w=dest/'work'/m
                assert (w/'tc.v').resolve()==(CASES/n/'tc.v').resolve() and (w/'cells.lib').resolve()==LIB.resolve()
                if sc=='sdc':assert (w/'tc.sdc').resolve()==(CASES/n/'tc.sdc').resolve()
                rows[m]=checkmap(w,r,sc)
            best=rows[rec['chosen']]
            assert sha(dest/'net.v')==best['net']==rec['net_sha256'] and sha(dest/'candidate.v')==best['rtl']
            rec.update(start_utc=ts,wall_s=wall)
            results[app]=rec
        a,b=results['old'],results['new']
        assert 'base' not in b['measurements']
        assert a['vectors']==b['vectors']
        orig=a['measurements']['base']
        for r in b['measurements'].values():
            assert all(r['steps'][k]==v for k,v in orig['steps'].items() if k!='run.ys')
        winner=b['measurements'][b['chosen']]
        # Record quality separately, never drop a case or choose using the original.

        out.mkdir()
        for app in order:
            d=out/app
            d.mkdir()
            for name in ['net.v','candidate.v','run.ys','synth.log']+(['sta.log'] if sc=='sdc' else []):
                (td/app/name).replace(d/name)
        rec=dict(case=n,scenario=sc,kind=job['kind'],order=order,group=groups.index(g),socket=node(g[0]),
                 rtl=sha(CASES/n/'tc.v'),sdc=sha(CASES/n/'tc.sdc') if sc=='sdc' else None,**results)
        write(out/'result.json',rec)
p=argparse.ArgumentParser()
p.add_argument('--id',required=True)
p.add_argument('--plan',type=Path,required=True)
p.add_argument('--quads',type=Path,required=True)
p.add_argument('-j',type=int,default=24)
p.add_argument('--smoke',nargs='+')
args=p.parse_args()
assert args.id.isalnum() and ROOT==Path.cwd() and 1<=args.j<=24
base=ROOT/'build'/'verify232'/args.id
base.mkdir(parents=True)
for d in ('sdc','free','errors','tmp','scratch'): (base/d).mkdir()
os.environ.update(TMPDIR=str(base/'tmp'),PYTHONDONTWRITEBYTECODE='1')
plan=read(args.plan)
assert plan==prepare(CASES)
groups=read(args.quads)['groups']
if args.smoke:
    plan=[t for t in plan if t['case'] in args.smoke]
    assert len(plan)==len(args.smoke)
    groups=groups[:args.j]
else:
    assert len(groups)==24 and args.j==24
    assert Counter(node(g[0]) for g in groups)=={0:12,1:12}
assert all(len(g)==4 and len(set(node(c) for c in g))==1 for g in groups)
cores=[c for g in groups for c in g]
def siblings(i):
    return (SYS/f'cpu{i}/topology/thread_siblings_list').read_text().strip()
assert len(set(siblings(i) for i in cores))==len(cores)
def cpulist(s):
    for item in s.split(','):
        ids=list(map(int,item.split('-')))
        yield from range(ids[0],ids[-1]+1)
sibling={c:[i for i in cpulist(siblings(c)) if i!=c] for c in cores}
logical=cores+[s for ss in sibling.values() for s in ss]
def bounds():
    if args.smoke:return {}
    return {c:[freq(c,'scaling_min_freq'),freq(c,'scaling_max_freq')] for c in logical}
before=bounds()
if not args.smoke:
    assert len(logical)==len(set(logical))==192 and all(b==[3000000,3000000] for b in before.values())
def cache(c):
    path=SYS/f'cpu{c}/cache/index3'
    assert (path/'level').read_text().strip()=='3'
    return (path/'shared_cpu_list').read_text().strip()
l3=[sorted({cache(c) for c in g}) for g in groups]
if not args.smoke:
    assert all(len(a)==1 for a in l3) and len({a[0] for a in l3})==24
    topo=read(args.quads)['topology']
    assert all(not topo[c]['other_affinity'] and topo[c]['busy_pct']<5 for c in logical)
    assert all(topo[c]['l3']==cache(c) and topo[c]['siblings']==siblings(c) for c in logical)
meta=dict(groups=groups,l3=l3,siblings=sibling,bounds_khz=before,fixed=not args.smoke,entry=digest(),
    cpu=next(l.split(':',1)[1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),
    plan_sha256=sha(args.plan),parallel=args.j,driver='amd-pstate-epp' if not args.smoke else 'smoke')
stop=threading.Event()
def stat():
    rows={}
    for row in Path('/proc/stat').read_text().splitlines():
        if not row.startswith('cpu') or not row[3:4].isdigit():continue
        k,*r=row.split()
        v=list(map(int,r[:8]))
        rows[int(k[3:])]=(sum(v),v[3]+v[4])
    return rows
def monitor():
    if args.smoke:return
    last=stat()
    with (base/'frequency.csv').open('x') as f:
        out=csv.writer(f)
        out.writerow(['utc','cpu','busy_pct','sibling_busy_pct','scaling_cur_khz'])
        while not stop.wait(1):
            now=stat()
            ts=round(time.time(),4)
            def busy(i):return round(100*(1-(now[i][1]-last[i][1])/max(1,now[i][0]-last[i][0])),2)
            for c in cores:out.writerow([ts,c,busy(c),busy(sibling[c][0]),freq(c,'scaling_cur_freq')])
            f.flush()
            last=now
            if bounds()!=before:
                stop.set()
                raise RuntimeError('frequency policy changed')
jobs=queue.Queue()
for job in plan:jobs.put(job)
counts=Counter()
lock=threading.Lock()
free=set(range(len(groups)))
spent=[0. for _ in groups]
running={}
node_id=[node(g[0]) for g in groups]
def reserve():
    with lock:
        now=time.monotonic()
        total=[v+(now-running[i] if i in running else 0) for i,v in enumerate(spent)]
        socket_load={s:sum(v for j,v in enumerate(total) if node_id[j]==s) for s in set(node_id)}
        i=min(free,key=lambda i:(socket_load[node_id[i]],spent[i],i))
        free.remove(i)
        running[i]=now
        return i
def release(i):
    with lock:
        spent[i]+=time.monotonic()-running.pop(i)
        free.add(i)
def worker():
    while not stop.is_set():
        try:job=jobs.get_nowait()
        except queue.Empty:break
        i=reserve()
        try:
            for sc,leading in zip(job['scenes'],job['first']):
                pair(job,sc,leading,groups[i])
            status='ok'
        except Exception:
            status='errors'
            (base/'errors'/(job['case']+'.log')).write_text(traceback.format_exc())
        finally:release(i)
        with lock:
            counts[status]+=1
            if counts['errors']>=3:stop.set()
            if sum(counts.values())%25==0 or status=='errors' or sum(counts.values()) in (1,5,10,len(plan)):
                print(dict(counts), round(time.time()-meta['start'],2),job['case'],flush=True)
meta['start']=time.time()
write(base/'meta.json',meta)
print('RUN',args.id,len(groups),'quads',args.j,'active',len(plan),'circuits',flush=True)
with cf.ThreadPoolExecutor(args.j+1) as pool:
    probe=pool.submit(monitor)
    try:
        for f in [pool.submit(worker) for _ in range(args.j)]:f.result()
    finally:stop.set()
    probe.result()
meta.update(end=time.time(),counts=dict(counts),bounds_after_khz=bounds(),group_seconds=spent)
meta['code_unchanged']=digest()==meta['entry']
write(base/'meta.json',meta)
print('DONE',meta['counts'],round(meta['end']-meta['start'],2),flush=True)
assert meta['code_unchanged'] and meta['counts']=={'ok':len(plan)} and meta['bounds_after_khz']==before
