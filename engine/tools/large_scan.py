"""Measure all 5,000 original circuits, then freeze a size-ranked cohort."""
import argparse
import concurrent.futures as fut
import csv
import json
from pathlib import Path
import re
import shutil
import tempfile
import time

from variants import ROOT, CASES
from analyze import save
from bench import job
import v2_flow

DEST = ROOT/'reports/scale'
LOCK = ROOT/'lock/scale'


def measure(name):
    text = (CASES/name/'tc.v').read_text()
    kind = re.search(r'// operation: (\w+)',text)[1]
    try:
        result = job((name,'base'))
    except Exception:
        # Handles STA versions that reject concatenated assignment targets.
        result = v2_flow.map_one(name,'base')
    return dict(case=name,kind=kind,**{k:result[k] for k in ('area','tns','worst_slack','seconds')})


def freeze(rows):
    assert len(rows)==5000 and {r['case'] for r in rows}=={f'case_{i:04}' for i in range(1,5001)}
    rows.sort(key=lambda r:(-r['area'],r['case']))
    for i,r in enumerate(rows,1):
        r['rank_area']=i
    save(DEST/'base_all.csv',rows)
    seen={n for which in ('pilot','holdout') for n in (ROOT/f'lock/{which}.txt').read_text().splitlines()}
    large = rows[:100]
    # Out of adjacent pairs by descending area, hold out one not seen in V2.
    # If both have been seen, take the nearest remaining unseen example instead.
    train, test=[], []
    for i in range(0,len(large),2):
        pair=[r['case'] for r in large[i:i+2]]
        if pair[1] in seen:pair.reverse()
        train.append(pair[0])
        (train if pair[1] in seen else test).append(pair[1])
    while len(test)<50:
        name=next(n for n in reversed(train) if n not in seen)
        train.remove(name);test.append(name)
    assert len(train)==len(test)==50 and not (set(test)&(seen|set(train)))
    for label,group in [('train',train),('test',test),('top100',[r['case'] for r in large])]:
        file=LOCK/f'{label}.txt'
        content=''.join(f'{name}\n' for name in group)
        if file.exists() and file.read_text()!=content:raise RuntimeError('Changed cohort '+label)
        file.write_text(content)
    print('locked',len(train),len(test),large[0],large[-1],flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('-j',type=int,default=4)
    parser.add_argument('--from-csv',action='store_true')
    args=parser.parse_args()
    DEST.mkdir(exist_ok=True,parents=True); LOCK.mkdir(exist_ok=True,parents=True)
    if args.from_csv:
        with (DEST/'base_all.csv').open() as f: rows=list(csv.DictReader(f))
        for r in rows:
            for k in ('area','tns','worst_slack','seconds'): r[k]=float(r[k])
        freeze(rows)
        return
    cache=ROOT/'build/scale/baseline'
    cache.mkdir(parents=True,exist_ok=True)
    names=sorted(p.parent.name for p in CASES.glob('case_*/tc.v'))
    assert len(names)==5000
    rows=[]; bad=[]
    def one(name):
        out=cache/(name+'.json')
        if out.exists():return json.loads(out.read_text())
        r=measure(name)
        tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(r));tmp.replace(out)
        return r
    t=time.monotonic()
    with tempfile.TemporaryDirectory() as scratch, fut.ThreadPoolExecutor(args.j) as pool:
        v2_flow.STORE=Path(scratch)
        pending={pool.submit(one,n):n for n in names}
        for future in fut.as_completed(pending):
            try: rows.append(future.result())
            except Exception as exc:
                bad.append(pending[future]); print('ERROR',bad[-1],repr(exc),flush=True)
            if len(rows)%100==0 or len(rows)==1:print('measured',len(rows),'s',round(time.monotonic()-t,2),flush=True)
    if bad:raise SystemExit(str(bad))
    freeze(rows)


if __name__=='__main__':main()
