"""Fresh end-to-end V4 runs on public designs with per-route checks.
This is a functional validation, without CPU frequency manipulation or timing claims.
"""
import argparse, concurrent.futures as cf, csv, gzip, hashlib, json, os, queue, re
from pathlib import Path
import subprocess, tempfile
from scan import V4,E,h

def readscan(name):
    with (V4/'reports'/f'scan-{name}.csv').open() as f:return {r['case']:r for r in csv.DictReader(f)}

def tasks(full):
    for sc,tag in (('sdc','wide'),('free','compact')):
        scan=readscan(tag)
        assert len(scan)==5000
        for i,r in enumerate(sorted(scan.values(),key=lambda r:r['case'])):
            if full or int(r['changed']) or r['kind']=='muladd' or i%100==0:
                yield sc,r

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def execute(job,cpus,results):
    scene,scan=job
    case=scan['case']
    d=E/'cases/case'/case
    with tempfile.TemporaryDirectory(dir=V4/'tmp') as t:
        work=Path(t)/'trial'
        cmd=['taskset','-c',','.join(map(str,cpus)),'bash',E/'run.sh','--rtl',d/'tc.v',
             '--lib',E/'cases/lib/gscl45nm.lib','--out',work]
        if scene=='sdc':cmd+=['--sdc',d/'tc.sdc']
        p=subprocess.run(cmd,cwd=E,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=480)
        if p.returncode:raise RuntimeError(p.stdout[-1200:])
        rec=json.loads((work/'decision.json').read_bytes())
        assert rec['simulation']=='PASS' and not rec['archived_base'] and rec['cpus']==sorted(cpus)
        assert len(rec['measurements'])==4 and rec['scenario']==scene
        assert rec['case']==case and rec['measurements']['flex']['route']==scan['route']
        for mode,m in rec['measurements'].items():
            impl=work/'work'/mode
            m['net']=h(impl/'net.v');m['rtl']=h(impl/'candidate.v')
            m['abc']=sha(impl/'map.abc')
            log=(impl/'synth.log').read_text()
            assert all('Executing '+k+' pass' in log for k in ('PROC','SYNTH','TECHMAP','ABC','OPT_SHARE','SHARE'))
            if scene=='sdc':
                assert (impl/'tc.sdc').resolve()==(d/'tc.sdc').resolve()
                assert 'read_sdc tc.sdc' in (impl/'sta.tcl').read_text()
            else:assert not (impl/'tc.sdc').exists() and 'tns' not in m
        assert rec['measurements']['flex']['rtl']==scan['rtl']
        assert rec['measurements'][rec['chosen']]['net']==h(work/'net.v')
        assert rec['net_sha256']==sha(work/'net.v')
        # Retain the raw file hash and record the canonical one for other compiler banners.
        if rec['net_sha256']!=h(work/'net.v'):
            rec['original_file_sha256']=rec['net_sha256']
            rec['net_sha256']=h(work/'net.v')
        del rec['selection_s'], rec['with_simulation_s']
        rec['source']=sha(d/'tc.v')
        rec['sdc']=sha(d/'tc.sdc') if scene=='sdc' else None
        out=results/(case+'-'+scene+'.json')
        out.with_suffix('.tmp').write_text(json.dumps(rec,separators=(',',':'))+'\n')
        out.with_suffix('.tmp').rename(out)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('quads',type=Path)
    p.add_argument('results',type=Path)
    p.add_argument('-j',type=int,required=True)
    p.add_argument('--full', action='store_true', help='Cover both scenarios for every design')
    args=p.parse_args()
    assert __debug__ and 1<=args.j<=25
    groups=json.loads(args.quads.read_bytes())['groups']
    assert len(groups)>=args.j
    topology=Path('/sys/devices/system/cpu')
    siblings=set()
    for g in groups:
        assert len(g)==4 and len({(topology/f'cpu{c}/topology/physical_package_id').read_text() for c in g})==1
        for c in g:siblings.add((topology/f'cpu{c}/topology/thread_siblings_list').read_text())
    assert len(siblings)==4*len(groups)
    args.results.mkdir(exist_ok=True)
    plan=sorted(tasks(args.full),key=lambda t:-(E/'cases/case'/t[1]['case']/'tc.v').stat().st_size)
    q=queue.Queue()
    for sc,r in plan:
        if not (args.results/(r['case']+'-'+sc+'.json')).is_file():q.put((sc,r))
    print('plan',len(plan),'remaining',q.qsize(),flush=True)
    groups_q=queue.Queue()
    for g in groups:groups_q.put(g)
    def worker():
        while True:
            try:job=q.get_nowait()
            except queue.Empty:return
            g=groups_q.get()
            try:execute(job,g,args.results)
            except Exception as exc:
                print('ERROR',job,repr(exc),flush=True)
                raise
            finally:groups_q.put(g)
            if q.qsize()%100==0:print('remaining to start',q.qsize(),flush=True)
    with cf.ThreadPoolExecutor(args.j) as pool:
        fs=[pool.submit(worker) for _ in range(args.j)]
        for f in fs:f.result()
    assert all((args.results/(r['case']+'-'+sc+'.json')).is_file() for sc,r in plan)
    print('PASS',len(plan),flush=True)
if __name__=='__main__':main()
