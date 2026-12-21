"""Ten fresh V3 runs on one group of four processors. Never reuse synthesized candidates."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from variants import ROOT
from analyze import save

p=argparse.ArgumentParser()
p.add_argument('output',type=Path)
p.add_argument('--fresh-balanced',action='store_true',help='regenerate the baseline alongside all three candidates')
args=p.parse_args()
out=args.output.resolve()
cpus=sorted(os.sched_getaffinity(0))
if len(cpus)!=4:p.error('Select four processors with taskset')
out.mkdir(parents=True)
ns=(ROOT/'lock/scale/top100.txt').read_text().split()
with (ROOT/'reports/scale/audit.csv').open() as f:
    expected={(r['case'],r['mode']):r['sha256'] for r in csv.DictReader(f)}
rows=[]
for rank in range(5,100,10):
    n=ns[rank-1]
    d=out/n
    t=time.monotonic()
    mode=['--policy','balanced'] if args.fresh_balanced else ['--policy','single','--archived-base']
    subprocess.run([sys.executable,ROOT/'tools/large_choose.py',n,d,*mode],
                   stdout=subprocess.DEVNULL,check=True,cwd=ROOT)
    elapsed=time.monotonic()-t
    row=json.loads((d/'decision.json').read_text())
    digest=hashlib.sha256((d/'net.v').read_bytes()).hexdigest()
    assert digest==expected[n,row['chosen']],(n,row)
    rows.append(dict(rank=rank,**row,wall_s=elapsed,cpus=','.join(map(str,cpus)),sha256=digest))
    save(out/'timing.csv',rows)
    print(n,rank,round(row['selection_s'],3),round(elapsed,3),flush=True)
