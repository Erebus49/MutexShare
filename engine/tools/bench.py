"""Compare native RTLIL candidates. All flows share the exact same backend."""
import argparse, csv, re, subprocess, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from variants import ROOT, CASES, PLUGIN, YOSYS, MODES, command, sample

def run(args,wd):
    p=subprocess.run(['timeout','-k','10','240',*args],cwd=wd,stdout=subprocess.PIPE,
                     stderr=subprocess.STDOUT,text=True)
    if p.returncode or re.search(r'^(Error:|ERROR:)',p.stdout,re.M):
        raise RuntimeError(p.stdout[-2200:])
    return p.stdout

def measure(name,mode,wd):
    start=time.monotonic()
    wd.mkdir()
    for f in ['tc.v','tc.sdc']:(wd/f).symlink_to(CASES/name/f)
    (wd/'cells.lib').symlink_to(ROOT/'cases/lib/gscl45nm.lib')
    (wd/'abc.constr').write_text("set_driving_cell BUFX2\nset_load 0.0\n")
    (wd/'map.abc').write_text('strash; dretime; retime -o -D 600; map -D 600; cleanup; '
                              'buffer; upsize -D 600; dnsize -D 600; stime -p\n')
    ys=('read_verilog tc.v; hierarchy -check -top tc; proc; opt_clean; '+command(name,mode)+
        'opt_clean; check -assert; write_verilog -noattr candidate.v; synth -top tc -noabc; '
        'abc -liberty cells.lib -constr abc.constr -script map.abc; clean -purge; '
        'stat -liberty cells.lib; write_verilog -noattr -noexpr -nohex -nodec net.v')
    (wd/'run.ys').write_text(ys.replace('; ','\n')+'\n')
    (wd/'flow.tcl').write_text('read_liberty cells.lib\nread_verilog net.v\nlink_design tc\n'
                               'read_sdc tc.sdc\nreport_tns -digits 6\nreport_worst_slack -digits 6\nexit\n')
    log=run([YOSYS,'-Q','-T','-m',PLUGIN,'-s','run.ys'],wd)
    (wd/'synth.log').write_text(log)
    area=float(re.search(r'Chip area for module .*?:\s+([\d.]+)',log)[1])
    assert 'of which used for sequential elements: 0.000000' in log
    sta=run([ROOT/'deps/usr/bin/sta','-no_init','-exit','flow.tcl'],wd)
    if 'Warning:' in sta: raise ValueError(sta[-1500:])
    (wd/'sta.log').write_text(sta)
    tns=float(re.search(r'^tns ([-\d.]+)',sta,re.M)[1])
    slack=float(re.search(r'^worst slack ([-\d.]+)',sta,re.M)[1])
    assert area>0 and tns<=0
    fields=dict(re.findall(r'(\w+)=(\d+)',re.search(r'^mutex_share .*? (regions=.*)$',log,re.M)[1])) if mode!='base' else {}
    return dict(case=name,mode=mode,area=area,tns=tns,worst_slack=slack,
                rewritten=int(fields.get('rewritten',0)),cross=int(fields.get('cross',0)),
                blocked=int(fields.get('late',0)),seconds=round(time.monotonic()-start,5))

def job(pair,save=None):
    name,mode=pair
    try:
        if save is not None:
            return measure(name,mode,save/name/mode)
        with tempfile.TemporaryDirectory() as tmp:
            return measure(name,mode,Path(tmp)/mode)
    except Exception as e:
        raise RuntimeError(f'While evaluating {name} {mode}') from e

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('-j',type=int,default=4)
    ap.add_argument('--ids',nargs='+')
    ap.add_argument('--modes',nargs='+',choices=MODES,default=MODES)
    ap.add_argument('--save',type=Path,help='New directory for per-mode netlists and logs')
    ap.add_argument('--csv',type=Path)
    args=ap.parse_args()
    names=args.ids or sample()
    assert names and all(re.fullmatch('case_[0-9]{4}',n) for n in names)
    if args.save:
        args.save.mkdir(parents=True)
        for name in names:(args.save/name).mkdir()
    file=args.csv or ROOT/'reports'/('custom.csv' if args.ids else 'pilot.csv')
    with file.open('w') as out, ThreadPoolExecutor(args.j) as pool:
        jobs=[(name,mode) for name in names for mode in args.modes]
        for i,row in enumerate(pool.map(lambda p:job(p,args.save),jobs)):
            if not i:
                writer=csv.DictWriter(out,fieldnames=list(row),lineterminator='\n')
                writer.writeheader()
            writer.writerow(row)
            out.flush()
            print(i+1, *row.values(),flush=True)
