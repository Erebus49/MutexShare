"""Differentially check each new mapped network as well as its pre-map RTL."""
from pathlib import Path
import concurrent.futures as fut
import argparse
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from large_map import STORE, names, OUT
from v2_outputs import cell_library,compare_files
from analyze import save

from large_policy import FINAL


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--group',choices=['train','test','top100'],default='train')
    p.add_argument('--ids',nargs='+')
    p.add_argument('-j',type=int,default=4)
    p.add_argument('--force',action='store_true')
    args=p.parse_args()
    lib=cell_library()
    ns=args.ids or names(args.group)
    start=time.monotonic()
    def check(n):
        d=STORE/n
        paths={m+'_'+tag:d/m/f for m in FINAL for tag,f in [('rtl','candidate.v'),('gates','net.v')]}
        return compare_files(n,lib,args.force,paths,d/'large_check.json',timeout=600)
    rows=[];bad=[]
    with fut.ThreadPoolExecutor(args.j) as pool:
        jobs={pool.submit(check,n):n for n in ns}
        for i,job in enumerate(fut.as_completed(jobs),1):
            try:r=job.result()
            except Exception as e:
                bad.append(jobs[job]); print('ERROR',jobs[job],repr(e),flush=True);continue
            print(i,r['case'],r['vectors'],r['simulation'],round(time.monotonic()-start,2),flush=True)
            rows.append(r)
    if bad:raise SystemExit(str(bad))
    if not args.ids:
        save(OUT/('verified_'+args.group+'.csv'),sorted(rows,key=lambda r:r['case']))


if __name__=='__main__':main()
