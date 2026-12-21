"""Consistent pre/post flow for all measured alternatives, with actual output timing."""
import concurrent.futures as fut, csv, json, re, sys, argparse, os, time
from pathlib import Path
from bench import run
from variants import ROOT,CASES,YOSYS,PLUGIN,MODES,command
STORE=Path(os.environ.get('MS_EVAL_DIR',ROOT/'build/v2')).resolve()
RESULTS=ROOT/'reports/v2'
LIB=ROOT/'cases/lib/gscl45nm.lib'
def names(split):
    return (ROOT/'lock'/(split+'.txt')).read_text().splitlines()
def link(d):
    d.mkdir(exist_ok=True,parents=True)
    for f in ('tc.v','tc.sdc'):
        if not (d/f).exists():(d/f).symlink_to(CASES/d.parent.name/f)
    if not (d/'cells.lib').exists():(d/'cells.lib').symlink_to(LIB)
def eval_sta(d,net='net.v'):
    (d/'sta.tcl').write_text(f'read_liberty cells.lib\nread_verilog {net}\nlink_design tc\n'
        'read_sdc tc.sdc\nreport_tns -digits 6\nreport_worst_slack -digits 6\n'
        'report_checks -format end -group_count 100000 -digits 6 -no_line_splits\nexit\n')
    sta=run([ROOT/'deps/usr/bin/sta','-no_init','-exit','sta.tcl'],d)
    (d/'sta.log').write_text(sta)
    if 'Warning:' in sta or 'Error:' in sta:raise RuntimeError(sta[:1100])
    tns=float(re.search(r'^tns ([-\d.]+)',sta,re.M)[1])
    slack=float(re.search(r'^worst slack ([-\d.]+)',sta,re.M)[1])
    endpoints={}
    for port,required,arr,s in re.findall(r'^\s*(\S+) \(output\)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+\(',sta,re.M):
        if port in endpoints:raise ValueError(port)
        endpoints[port]=[float(arr),float(s)]
    if not endpoints or abs(sum(min(0,x[1]) for x in endpoints.values())-tns)>0.001+abs(tns)*2e-6:
        raise RuntimeError((d,tns,len(endpoints),sta[:1050]))
    (d/'timing.json').write_text(json.dumps(endpoints))
    return tns,slack
def area(log):
    assert 'of which used for sequential elements: 0.000000' in log
    return float(re.search(r'Chip area for module .*?:\s+([\d.]+)',log)[1])
def map_one(name,mode,force=False,split='pilot'):
    d=STORE/name/mode
    if (d/'metrics.json').exists() and not force:return json.loads((d/'metrics.json').read_text())
    t=time.perf_counter()
    link(d)
    (d/'abc.constr').write_text("set_driving_cell BUFX2\nset_load 0.0\n")
    (d/'map.abc').write_text('strash; dretime; retime -o -D 600; map -D 600; cleanup; '
        'buffer; upsize -D 600; dnsize -D 600; stime -p\n')
    if mode in MODES:
        plugin=PLUGIN
        cmd=command(name,mode)
    else:
        plugin=PLUGIN
        cmd=time_command(name,mode,d,force)
    ys=('read_verilog tc.v; hierarchy -check -top tc; proc; opt_clean; '+cmd+
        'opt_clean; check -assert; write_verilog -noattr candidate.v; synth -top tc -noabc; '
        'abc -liberty cells.lib -constr abc.constr -script map.abc; clean -purge; '
        'stat -liberty cells.lib; write_verilog -noattr -noexpr -simple-lhs -nohex -nodec net.v; '
        'read_liberty -lib -ignore_miss_func cells.lib; write_json gates.json')
    if mode=='probe':
        ys=ys.split('read_liberty -lib')[0]
    (d/'run.ys').write_text(ys.replace('; ','\n')+'\n')
    log=run([YOSYS,'-Q','-T','-m',plugin,'-s','run.ys'],d)
    (d/'synth.log').write_text(log)
    a=area(log)
    tns,w=eval_sta(d)
    row=dict(case=name,mode=mode,area=a,tns=tns,worst_slack=w,seconds=round(time.perf_counter()-t,5))
    (d/'metrics.json').write_text(json.dumps(row))
    return row

def time_command(name,mode,d,force=False):
    if mode=='partial':return 'mutex_share -partial; '
    if mode=='probe':return 'mutex_share -tap; '
    if mode=='timed':
        timing=STORE/name/'probe/timing.json'
        if force or not timing.is_file():map_one(name,'probe',force)
        times=json.loads(timing.read_text())
        pins=[f'{pin} {round(1000*t[0])}' for pin,t in times.items() if pin.startswith('msprobe_')]
        if not pins:raise ValueError(f'No measured timing for {name}')
        (d/'arrivals.txt').write_text('\n'.join(pins)+'\n')
        return 'mutex_share -timed arrivals.txt; '
    raise NotImplementedError(mode)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--split',choices=['pilot','holdout','both'],default='pilot')
    ap.add_argument('--modes',nargs='+',default=MODES)
    ap.add_argument('--ids',nargs='+')
    ap.add_argument('-j',type=int,default=4)
    ap.add_argument('--force',action='store_true')
    args=ap.parse_args()
    ids=args.ids or (names('pilot')+names('holdout') if args.split=='both' else names(args.split))
    assert all(re.fullmatch(r'case_\d{4}',n) for n in ids)
    pairs=[(n,v) for n in ids for v in args.modes]
    error=[]
    with fut.ThreadPoolExecutor(args.j) as pool:
        jobs={pool.submit(map_one,n,v,args.force,args.split):(n,v) for n,v in pairs}
        for i,job in enumerate(fut.as_completed(jobs)):
            try: print(i+1,*job.result().values(),flush=True)
            except Exception as e:
                error.append(jobs[job]); print('ERROR',jobs[job],repr(e),flush=True)
    if error:raise SystemExit(str(error))
if __name__=='__main__': main()
