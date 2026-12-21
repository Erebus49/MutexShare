"""Generate a fresh large-design implementation and export only after a functional check."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from variants import ROOT, CASES
from large_policy import FINAL, POLICIES, choose_large,gains
from analyze import save


def main():
    t=time.monotonic()
    p=argparse.ArgumentParser()
    p.add_argument('case')
    p.add_argument('output',type=Path)
    p.add_argument('--policy',choices=POLICIES,default='balanced')
    p.add_argument('--archived-base',action='store_true',help='use the locked original-design measurement if its inputs match')
    p.add_argument('-j',type=int,default=4)
    args=p.parse_args()
    n='case_'+args.case.removeprefix('case_').zfill(4)
    if not re.fullmatch(r'case_\d{4}',n) or not (CASES/n/'tc.v').is_file():p.error('Expected a public case number')
    out=args.output.resolve()
    if out.exists():p.error('Use a new output directory')
    os.environ['MS_EVAL_DIR']=str(out/'work')
    from large_map import map_large,STORE,OUT
    modes=list(FINAL[:1] if args.policy=='single' else FINAL)
    rows={}
    if args.archived_base:
        import hashlib
        with (ROOT/'lock/scale/input_hashes.csv').open() as f:
            digest=next((r for r in csv.DictReader(f) if r['case']==n),None)
        if not digest:p.error('This case has no locked inputs. Omit --archived-base.')
        for key,path in [('rtl',CASES/n/'tc.v'),('sdc',CASES/n/'tc.sdc'),('lib',ROOT/'cases/lib/gscl45nm.lib')]:
            if hashlib.sha256(path.read_bytes()).hexdigest()!=digest[key]:p.error('Input change in '+key)
        with (OUT/'base_all.csv').open() as f:
            ref=next(r for r in csv.DictReader(f) if r['case']==n)
        rows['base']=dict(case=n,mode='base',**{k:float(ref[k]) for k in ('area','tns','worst_slack')})
    else:modes.insert(0,'base')
    out.mkdir(parents=True)
    with ThreadPoolExecutor(args.j) as pool:
        jobs={m:pool.submit(map_large,n,m) for m in modes}
        for m,f in jobs.items():rows[m]=f.result()
    winner=choose_large(rows['base'],rows,args.policy)
    if winner['mode']=='base' and args.archived_base:
        rows['base']=map_large(n,'base')
        winner=choose_large(rows['base'],rows,args.policy)
    chosen=winner['mode'];src=STORE/n/chosen
    selected=time.monotonic()
    sys.path.insert(0,str(ROOT/'tests'))
    from large_bits import Graph,vectors,oracle,pack,check_net
    g=Graph((CASES/n/'tc.v').read_text())
    stimuli=list(dict.fromkeys(list(vectors(g,n,64))+list(vectors(g,n,512))))
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td)
        (wd/'cells.lib').symlink_to(ROOT/'cases/lib/gscl45nm.lib')
        rtl={'gold':(CASES/n/'tc.v').read_text(),'candidate':(src/'candidate.v').read_text()}
        expected=oracle(wd,n,g,stimuli,rtl)
        check_net(wd,n,chosen,src/'net.v',pack(g.ins,g,stimuli),pack(g.outs,g,expected),len(stimuli))
    for f in ('net.v','candidate.v','sta.log','synth.log','run.ys'):
        shutil.copyfile(src/f,out/f)
    save(out/'measurements.csv',[{k:r[k] for k in ['case','mode','area','tns','worst_slack']} for r in rows.values()])
    a,tg=gains(rows['base'],winner)
    result=dict(case=n,policy=args.policy,chosen=chosen,area_pct=a,tns_pct=tg,
                worst_change_ns=winner['worst_slack']-rows['base']['worst_slack'],
                selection_s=selected-t,with_simulation_s=time.monotonic()-t,
                vectors=len(stimuli),simulation='PASS',archived_base=args.archived_base)
    (out/'decision.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
    print('Results',out)


if __name__=='__main__':main()
