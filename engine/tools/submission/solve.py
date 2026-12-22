"""Run one public-format circuit with optional SDC. Fresh mappings on up to four cores."""
import time
START = time.monotonic()
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from mapflow import ROOT, flow
from verify import oracle, pack, check_net

sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'tests')]
from large_policy import FINAL, choose, gains
from vectors import Graph, vectors

def select_cores():
    cores={}
    for cpu in sorted(os.sched_getaffinity(0)):
        sibs=Path(f'/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list')
        cores.setdefault(sibs.read_text().strip(),cpu)
        if len(cores)==4:
            break
    chosen=list(cores.values())
    os.sched_setaffinity(0,chosen)
    return chosen

def solve(rtl,lib,sdc,out):
    if not __debug__:
        raise RuntimeError('Python assertions are needed for validation')
    cpus=select_cores()
    case=rtl.parent.name
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',case):
        case='design'
    out.mkdir(parents=True)
    store=out/'work'
    with ThreadPoolExecutor(len(cpus)) as pool:
        jobs=[pool.submit(flow,m,store/m,rtl,lib,sdc) for m in ('base',)+FINAL]
        rows={r['mode']:r for r in (f.result() for f in jobs)}
    b=rows['base']
    v3,best=choose(rows,sdc is not None)
    chosen=best['mode']
    selected=time.monotonic()
    src=store/chosen
    text=rtl.read_text()
    graph=Graph(text)
    samples=list(dict.fromkeys([*vectors(graph,case,64),*vectors(graph,case,512)]))
    with tempfile.TemporaryDirectory(dir=out) as td:
        wd=Path(td)
        (wd/'cells.lib').symlink_to(lib)
        expected=oracle(wd,case,graph,samples,{'gold':text,'candidate':(src/'candidate.v').read_text()})
        check_net(wd,case,chosen,src/'net.v',pack(graph.ins,graph,samples),
                  pack(graph.outs,graph,expected),len(samples))
    checked=time.monotonic()
    for f in ['net.v','candidate.v','synth.log','run.ys']+(['sta.log'] if sdc else []):
        shutil.copyfile(src/f,out/f)
    rec=dict(case=case,scenario='sdc' if sdc else 'free',cpus=cpus,
             chosen=chosen,policy='v4_nonregression',prior_mode=v3['mode'],
             changed_vs_v3=(chosen!=v3['mode']),
             area_pct=100*(1-best['area']/b['area']),measurements=rows,
             selection_s=selected-START,with_simulation_s=checked-START,
             archived_base=False,vectors=len(samples),simulation='PASS',
             net_sha256=hashlib.sha256((out/'net.v').read_bytes()).hexdigest())
    if sdc:
        rec.update(tns_pct=gains(b,best)[1] if b['tns']<0 else None,
                   worst_change_ns=best['worst_slack']-b['worst_slack'])
    (out/'decision.json').write_text(json.dumps(rec,indent=2)+'\n')
    return rec

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('rtl','lib','sdc','out'):
        p.add_argument('--'+key,type=Path,required=(key!='sdc'))
    a=p.parse_args()
    if a.out.exists():p.error('Use a fresh output directory')
    for item in (a.rtl,a.lib,a.sdc):
        if item is not None and not item.is_file():p.error('No such file: '+str(item))
    result=solve(a.rtl.resolve(),a.lib.resolve(),a.sdc.resolve() if a.sdc else None,a.out.resolve())
    print(json.dumps(result))

if __name__=='__main__':
    main()
