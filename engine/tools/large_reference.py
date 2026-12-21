"""Re-run the complete locked V2 baseline on the large-design subset."""
import argparse
import concurrent.futures as fut
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from variants import ROOT
from analyze import choose, save

OUT=ROOT/'build/scale/reference'
LOCK=ROOT/'lock/scale'


def one(n):
    d=OUT/n
    if (d/'row.json').exists():return
    t=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='ys-large-') as tmp:
        os.environ['MS_EVAL_DIR']=tmp
        from v2_flow import map_one,STORE
        from bind import ALL,one as bind,read
        with fut.ThreadPoolExecutor(4) as pool:
            pending={m:pool.submit(map_one,n,m) for m in ['timed']+[k for k in ALL if k!='timed']}
            rows={m:pending[m].result() for m in ALL}
        mapped=time.monotonic()
        trials=bind(n,.4)
        for r in trials.values():
            if r['mixed']:rows[r['mode']]=read(STORE/n/r['mode']/'metrics.json')
        picks={p:choose(rows,p,list(rows))['mode'] for p in ('tns','area','strict')}
        record=dict(case=n,metrics=rows,trials=trials,picks=picks,
                    map_s=round(mapped-t,5),evaluation_s=round(time.monotonic()-t,5))
        d.mkdir(exist_ok=True,parents=True)
        for m in set(picks.values()):
            for f in ('net.v','candidate.v','sta.log'):
                shutil.copyfile(STORE/n/m/f,d/(m+'_'+f))
        path=d/'row.tmp'
        path.write_text(json.dumps(record,indent=1)+'\n')
        path.replace(d/'row.json')


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--single')
    ap.add_argument('--group',default='top100')
    ap.add_argument('-j',type=int,default=1)
    args=ap.parse_args()
    if args.single:
        one(args.single)
        return
    cohort=(LOCK/(args.group+'.txt')).read_text().split()
    OUT.mkdir(parents=True,exist_ok=True)
    def worker(name):
        with (OUT/(name+'.log')).open('w') as f:
            code=subprocess.call([sys.executable, __file__, '--single',name],stdout=f,stderr=subprocess.STDOUT)
        return code
    start=time.monotonic(); errors=[]
    with fut.ThreadPoolExecutor(args.j) as pool:
        pending={pool.submit(worker,n):n for n in cohort}
        for i,worker in enumerate(fut.as_completed(pending),1):
            n=pending[worker]
            if worker.result()!=0:
                errors.append(n);print('ERROR',n,flush=True)
            else:
                print(i,n,round(time.monotonic()-start,2),flush=True)
    if errors:raise SystemExit(str(errors))


if __name__=='__main__': main()
