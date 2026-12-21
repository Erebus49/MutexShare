"""Build public large-design candidates with a common mapper and real STA."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import time
from variants import ROOT, MODES, PLUGIN, YOSYS, command
os.environ.setdefault('MS_EVAL_DIR',str(ROOT/'build/scale/circuits'))
from v2_flow import STORE, map_one, link, run, area, eval_sta, time_command

DIRECT=MODES+('partial','timed')
LARGE=ROOT/'build/large_arith.so'
OUT=ROOT/'reports/scale'
LOCK=ROOT/'lock/scale'


def names(group):
    return (LOCK/f'{group}.txt').read_text().split()


def read(path):
    return json.loads(path.read_bytes())


def write_json(path, obj):
    part=path.with_suffix('.partial')
    part.write_text(json.dumps(obj,indent=1)+'\n')
    part.replace(path)


def synth_commands(mode, d, name):
    options=set(mode.split('_'))
    if options-{'native','guard','pack','booth','partial','timed','tree','heap'}:
        raise ValueError(mode)
    variants=options.intersection(('native','guard','partial','timed'))
    if len(variants)>1: raise ValueError(mode)
    variant=next(iter(variants),'base')
    if variant in MODES:
        front=command(name,variant)
    else:
        front=time_command(name,variant,d,False)
    if 'tree' in options:front+='opt_clean; balance_products; '
    synth='synth -top tc -noabc'+(' -booth' if 'booth' in options else '')
    if 'pack' in options:
        synth+=(' -run :fine; opt -fast -full; memory_map; opt -full; maccmap; '
                'opt -full; read_liberty -lib -ignore_miss_func cells.lib; pack_compressors; '
                'opt_clean; techmap; opt -fast; check -assert')
    if 'heap' in options:
        if 'pack' not in options or 'booth' in options:raise ValueError(mode)
        synth=synth.replace('maccmap; ', 'column_products; maccmap; ')
    return front,synth


def map_large(name,mode,force=False,graph=False):
    if mode in DIRECT:return map_one(name,mode,force)
    d=STORE/name/mode
    records=d/'metrics.json'
    if records.exists() and not force and (not graph or (d/'gates.json').exists()):
        return read(records)
    start=time.monotonic()
    link(d)
    (d/'abc.constr').write_text('set_driving_cell BUFX2\nset_load 0.0\n')
    (d/'map.abc').write_text('strash; dretime; retime -o -D 600; map -D 600; cleanup; '
                              'buffer; upsize -D 600; dnsize -D 600; stime -p\n')
    front,synth=synth_commands(mode,d,name)
    ys=('read_verilog tc.v; hierarchy -check -top tc; proc; opt_clean; '+front+
        'opt_clean; check -assert; write_verilog -noattr candidate.v; '+synth+
        '; abc -liberty cells.lib -constr abc.constr -script map.abc; clean -purge; '
        'stat -liberty cells.lib; write_verilog -noattr -noexpr -simple-lhs -nohex -nodec net.v')
    if graph:
        if 'pack' not in mode:ys+='; read_liberty -lib -ignore_miss_func cells.lib'
        ys+='; write_json gates.json'
    (d/'run.ys').write_text(ys.replace('; ','\n')+'\n')
    log=run([YOSYS,'-Q','-T','-m',PLUGIN,'-m',LARGE,'-s','run.ys'],d)
    (d/'synth.log').write_text(log)
    a=area(log)
    t,w=eval_sta(d)
    row=dict(case=name,mode=mode,area=a,tns=t,worst_slack=w,seconds=round(time.monotonic()-start,5))
    write_json(records,row)
    return row


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--ids',nargs='+')
    p.add_argument('--group',choices=['train','test','top100'],default='train')
    p.add_argument('--modes',nargs='+',default=['pack','pack_native','pack_guard'])
    p.add_argument('-j',type=int,default=4)
    p.add_argument('--force',action='store_true')
    p.add_argument('--graph',action='store_true')
    args=p.parse_args()
    group=args.ids or names(args.group)
    assert all(re.fullmatch(r'case_\d{4}',name) for name in group)
    assert all(re.fullmatch(r'[a-z_]+',m) for m in args.modes)
    assert len(set(args.modes))==len(args.modes)
    start=time.monotonic(); errors=[]
    with ThreadPoolExecutor(args.j) as pool:
        futures={pool.submit(map_large,name,m,args.force,args.graph):(name,m)
                 for name in group for m in args.modes}
        for i,f in enumerate(as_completed(futures),1):
            try: row=f.result()
            except Exception as e:
                errors.append(futures[f]);print('ERROR',futures[f],repr(e),flush=True);continue
            print(i,*row.values(),round(time.monotonic()-start,2),flush=True)
    if errors:raise SystemExit(str(errors))


if __name__=='__main__':main()
