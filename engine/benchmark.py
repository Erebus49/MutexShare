"""Run independent V5 and reference commands in separate output directories.
Each command sees only the inputs. The evaluator reads measurements after both have exited.
"""
import argparse, concurrent.futures, csv, json, os, queue, statistics, subprocess, tempfile, time
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def quads(total):
    buckets={};seen=set();groups=[]
    for c in sorted(os.sched_getaffinity(0)):
        path=Path('/sys/devices/system/cpu')/f'cpu{c}'/'topology'
        key=(path/'thread_siblings_list').read_text()
        if key in seen:continue
        seen.add(key)
        buckets.setdefault(int((path/'physical_package_id').read_text()),[]).append(c)
    while len(groups)<total:
        before=len(groups)
        for q in buckets.values():
            if len(q)>=4:
                groups.append(q[:4])
                del q[:4]
                if len(groups)==total:return groups
        if before==len(groups):raise SystemExit('Need four physical cores per worker on the same socket')
    return groups

def invoke(group,case,scene,lib,folder,old):
    script=ROOT/('tools/paired/old.sh' if old else 'run.sh')
    cmd=['taskset','-c',','.join(map(str,group)),'bash',str(script),
         '--rtl',str(case/'tc.v'),'--lib',str(lib),'--out',str(folder)]
    if scene=='sdc':cmd+=['--sdc',str(case/'tc.sdc')]
    t0=time.monotonic()
    cp=subprocess.run(cmd,capture_output=True,text=True,timeout=600)
    wall=time.monotonic()-t0
    if cp.returncode:raise RuntimeError((case,scene,cp.stderr[-1400:],cp.stdout[-600:]))
    r=json.loads((folder/'decision.json').read_bytes())
    assert r['cpus']==group and r['simulation']=='PASS' and r['scenario']==scene
    assert set(r['measurements'])==({'base'} if old else {'guard','native','arrival','flex'})
    r['wall_s']=wall
    return r

def execute(group,case,scene,lib,out,old_first):
    with tempfile.TemporaryDirectory(prefix='run-',dir=out) as t:
        records={}
        for old in (old_first,not old_first):
            label='original' if old else 'new'
            records[label]=invoke(group,case,scene,lib,Path(t)/label,old)
    r=records['new']; ref=records['original']
    assert r['vectors']==ref['vectors']
    b=ref['measurements']['base']; w=r['measurements'][r['chosen']]
    timed=scene=='sdc'
    (out/(case.name+'-'+scene+'.json')).write_text(json.dumps(records,indent=2)+'\n')
    return dict(case=case.name,scenario=scene,chosen=r['chosen'],first=next(iter(records)),base_area=b['area'],
          area=w['area'],area_pct=100*(1-w['area']/b['area']),base_tns=b.get('tns'),tns=w.get('tns'),
          tns_pct=100*(1-w['tns']/b['tns']) if timed and b['tns']<0 else None,
          base_slack=b.get('worst_slack'),worst_slack=w.get('worst_slack'),
          area_worse=w['area']>b['area'],tns_worse=timed and w['tns']<b['tns'],
          worst_worse=timed and w['worst_slack']<b['worst_slack'],
          simulation=r['simulation'],vectors=r['vectors'],wall_s=r['wall_s'],
          original_wall_s=ref['wall_s'],net_sha256=r['net_sha256'])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases',type=Path,default=ROOT/'cases')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--ids',type=int,nargs='+',help='optional subset of public case numbers')
    p.add_argument('-j',type=int,default=1,help='number of independent four-core workers')
    a=p.parse_args()
    if not __debug__:p.error('Assertions required')
    if a.j<1:p.error('worker count must be positive')
    ids=a.ids or list(range(1,5001))
    if len(set(ids))!=len(ids) or min(ids)<1 or max(ids)>5000:p.error('invalid case list')
    groups=quads(a.j)
    source=a.cases.resolve();lib=source/'lib/gscl45nm.lib'
    inputs=[source/'case'/f'case_{n:04d}' for n in ids]
    if not lib.is_file() or not all((d/f).is_file() for d in inputs for f in ('tc.v','tc.sdc')):
        p.error('missing public test files')
    out=a.out.resolve()
    out.mkdir(parents=True)
    tasks=queue.Queue()
    for i,d in enumerate(inputs):tasks.put((i,d))
    def worker(group):
        rows=[]
        while True:
            try:i,case=tasks.get_nowait()
            except queue.Empty:return rows
            scenes=('sdc','free') if int(case.name[-1])%2 else ('free','sdc')
            rows.extend(execute(group,case,sc,lib,out,(i%2==0)==(sc=='sdc')) for sc in scenes)
    with concurrent.futures.ThreadPoolExecutor(a.j) as pool:
        rows=[r for chunk in pool.map(worker,groups) for r in chunk]
    rows.sort(key=lambda r:(r['case'],r['scenario']))
    with (out/'decisions.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    summary={}
    for sc in ['sdc','free']:
        part=[v for v in rows if v['scenario']==sc]
        summary[sc]=dict(n=len(part),area_mean_pct=statistics.fmean(v['area_pct'] for v in part),
             tns_mean_pct=statistics.fmean(v['tns_pct'] for v in part) if sc=='sdc' and all(v['tns_pct'] is not None for v in part) else None,
             mean_wall_s=statistics.fmean(v['wall_s'] for v in part),over5=sum(v['wall_s']>5 for v in part),
             regressions=sum(v['area_worse'] or v['tns_worse'] for v in part),
             worst_worse=sum(v['worst_worse'] for v in part))
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))

if __name__=='__main__':main()
