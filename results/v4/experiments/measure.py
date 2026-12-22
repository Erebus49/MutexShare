"""Run only changed candidate mappings. Measurement phase, never used by the solver."""
import argparse, collections, concurrent.futures as cf, csv, hashlib, json, os
from pathlib import Path
import queue, re, sys, tempfile, time
from scan import V4,E,h

sys.path[:0]=[str(E/'tools/submission'),str(E/'tests')]
import mapflow
from vectors import Graph,vectors
from verify import pack,check_net,oracle

lib=E/'cases/lib/gscl45nm.lib'
areas={k:float(x) for k,x in re.findall(rb'(?m)^cell \((\w+)\) \{\s+(?:cell_footprint\s*:[^;]+;\s+)?area : ([\d.]+);',lib.read_bytes())}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def get_map(case,scan,sc,wd,mode):
    d=wd/sc
    rtl=E/'cases/case'/case/'tc.v'
    sdc=rtl.with_suffix('.sdc') if sc=='sdc' else None
    r=mapflow.flow(mode,d,rtl,lib,sdc)
    log=(d/'synth.log').read_text()
    assert all('Executing '+k+' pass' in log for k in ('PROC','SYNTH','SHARE','OPT_SHARE','TECHMAP','ABC'))
    if mode=='adaptive':
        assert r['route']==scan['route'] and h(d/'candidate.v')==scan['rtl']
        assert r.get('saved',0)==int(scan['saved'])
    net=(d/'net.v').read_bytes()
    counts=collections.Counter(re.findall(rb'^  (\S+) \S+ \($',net,re.M))
    assert counts and counts.keys()<=areas.keys()
    assert abs(sum(n*areas[k] for k,n in counts.items())-r['area'])<0.001
    if sdc:
        assert 'read_sdc tc.sdc' in (d/'sta.tcl').read_text()
        t=json.loads((d/'timing.json').read_bytes())
        assert abs(min(x[1] for x in t.values())-r['worst_slack'])<1e-5
    else:assert not (d/'tc.sdc').exists()
    r.update(case=case,scenario=sc,source=sha(rtl),sdc=sha(sdc) if sdc else None,abc=sha(d/'map.abc'),
             net=h(d/'net.v'),rtl=h(d/'candidate.v'),cells=sum(counts.values()))
    return r

def measure(scan,mode,groups,results):
    n=scan['case']
    g=groups.get()
    initial=os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0,g)
        with tempfile.TemporaryDirectory(dir=V4/'tmp') as td:
            wd=Path(td)
            with cf.ThreadPoolExecutor(2) as pool:
                maps=list(pool.map(lambda sc:get_map(n,scan,sc,wd,mode),['sdc','free']))
            assert maps[0]['rtl']==maps[1]['rtl']
            path=E/'cases/case'/n/'tc.v'
            s=path.read_text();graph=Graph(s)
            samples=list(dict.fromkeys([*vectors(graph,n,64),*vectors(graph,n,512)]))
            (wd/'cells.lib').symlink_to(lib.resolve())
            expected=oracle(wd,n,graph,samples,{'gold':s,'candidate':(wd/'sdc/candidate.v').read_text()})
            ins,outs=pack(graph.ins,graph,samples),pack(graph.outs,graph,expected)
            for r in maps:
                check_net(wd,n,mode,wd/r['scenario']/'net.v',ins,outs,len(samples))
                r.update(simulation='PASS',vectors=len(samples))
            partial=results/(n+'.tmp')
            partial.write_text(json.dumps(maps)+'\n')
            partial.rename(results/(n+'.json'))
    finally:
        os.sched_setaffinity(0,initial)
        groups.put(g)
    return n
def main():
    a=argparse.ArgumentParser()
    a.add_argument('scan',type=Path)
    a.add_argument('out',type=Path)
    a.add_argument('quads',type=Path)
    a.add_argument('--mode',default='adaptive')
    a.add_argument('-j',type=int,default=1)
    x=a.parse_args()
    assert __debug__ and 1<=x.j<=25
    x.out.mkdir(parents=True,exist_ok=True)
    with x.scan.open() as f:items=[r for r in csv.DictReader(f) if int(r['changed'])]
    items=[r for r in items if not (x.out/(r['case']+'.json')).is_file()]
    items.sort(key=lambda r:-(E/'cases/case'/r['case']/'tc.v').stat().st_size)
    quads=json.loads(x.quads.read_text())['groups'][:x.j]
    assert len(quads)==x.j
    base=Path('/sys/devices/system/cpu')
    physical=set()
    q=queue.Queue()
    for g in quads:
        assert len(g)==4 and len({(base/f'cpu{c}/topology/physical_package_id').read_text() for c in g})==1
        for c in g:physical.add((base/f'cpu{c}/topology/thread_siblings_list').read_text())
        q.put(g)
    assert len(physical)==x.j*4
    print('Mapping',len(items),'changed designs, workers',x.j,flush=True)
    err=0
    with cf.ThreadPoolExecutor(x.j) as t:
        jobs={t.submit(measure,r,x.mode,q,x.out):r['case'] for r in items}
        for i,j in enumerate(cf.as_completed(jobs),1):
            try:j.result()
            except Exception as e:
                print('ERROR',jobs[j],str(e)[-900:],flush=True);err+=1
            if i%40==0 or i==len(items): print('done',i,'errors',err,flush=True)
    if err:raise RuntimeError(err)
if __name__=='__main__': main()
