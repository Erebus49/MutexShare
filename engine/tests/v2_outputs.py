"""Compare saved RTL, mixed RTL and gate-level implementations to unmodified inputs."""
import argparse,csv,hashlib,json,re,subprocess,sys,tempfile,time
from pathlib import Path
from vectors import Graph,vectors
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from v2_flow import ROOT,CASES,STORE,RESULTS,YOSYS,names
from bench import run
from cec import prove_auto

def cell_library():
    lib=STORE/'cells.v'
    run([YOSYS,'-Q','-T','-p','read_liberty -ignore_miss_func "'+str(ROOT/'cases/lib/gscl45nm.lib')+'"; write_verilog -noattr cells.v'],STORE)
    return lib

def files(name):
    base=STORE/name
    items={'timed':base/'timed/candidate.v','partial':base/'partial/candidate.v'}
    for trial in json.loads((base/'binding.json').read_text()).values():
        if trial['mixed']:
            mode=trial['mode']
            items[mode+'_rtl']=base/mode/'candidate.v'
            items[mode+'_gates']=base/mode/'net.v'
    return items

def selected_gates(name):
    from analyze import choose
    from bind import ALL,read
    base = STORE / name
    modes = list(ALL)
    for trial in read(base / 'binding.json').values():
        if trial['mixed']:
            modes.append(trial['mode'])
    rows = {m: read(base / m / 'metrics.json') for m in modes}
    selected = {choose(rows, priority, modes)['mode'] for priority in ('tns', 'area', 'strict')}
    return {m: base / m / 'net.v' for m in sorted(selected)}


def simulate(name,lib,force,extra=(),direct=False,selected=False):
    paths=files(name) if not direct else {
        m: STORE/name/m/'candidate.v' for m in ['base','guard','native','private','late','timed','partial']}
    if selected:
        paths = selected_gates(name)
    for mode in extra:
        if not re.fullmatch(r'[a-z_]+',mode):raise ValueError(mode)
        paths['winner_'+mode+'_rtl']=STORE/name/mode/'candidate.v'
        paths['winner_'+mode+'_net']=STORE/name/mode/'net.v'
    metadata=STORE/name/('direct_verified.json' if direct else 'verified.json')
    if selected:
        metadata = STORE / name / 'selected_verified.json'
    return compare_files(name,lib,force,paths,metadata)


def compare_files(name,lib,force,paths,metadata,timeout=180):
    gold=CASES/name/'tc.v'
    inputs={'gold':gold,**paths}
    contents={n:p.read_text() for n,p in inputs.items()}
    digest=hashlib.sha256('\n'.join(contents.values()).encode()).hexdigest()
    if not force and metadata.exists():
        r=json.loads(metadata.read_text())
        if r['hash']==digest:return r
    g=Graph(contents['gold'])
    stimuli=list(vectors(g,name,64))
    ni=sum(g.w[x] for x in g.ins)
    no=sum(g.w[x] for x in g.outs)
    with tempfile.TemporaryDirectory() as tmp:
        wd=Path(tmp)
        (wd/'stimulus.mem').write_text(''.join(f'{v:x}\n' for v in stimuli))
        dut=[]
        tb=['module tb;',f'reg [{ni-1}:0] mem[0:{len(stimuli)-1}]; integer i;']
        tb.extend(f'reg [{g.w[n]-1}:0] {n};' for n in g.ins)
        for variant,text in contents.items():
            text,count=re.subn(r'\bmodule\s+tc\s*\(',f'module test_{variant}(',text)
            assert count==1,(name,variant)
            dut.append(re.sub(r'\bimpl_(\d+)\b',variant+r'_impl_\1',text))
            for n in g.outs:tb.append(f'wire [{g.w[n]-1}:0] {variant}_{n};')
            ports=[f'.{n}({n})' for n in g.ins]+[f'.{n}({variant}_{n})' for n in g.outs]
            tb.append(f'test_{variant} u_{variant}('+','.join(ports)+');')
            tb.append(f'wire [{no-1}:0] y_{variant}='+'{'+','.join(variant+'_'+n for n in g.outs)+'};')
        tb+=['initial begin $readmemh("stimulus.mem",mem);',f'for(i=0;i<{len(stimuli)};i=i+1) begin',
             '{'+','.join(g.ins)+'}=mem[i]; #1;']
        for v in paths:
            tb.append(f'if ((^y_gold === 1\'bx) || (y_gold !== y_{v})) $fatal(1,"{name} {v} mismatch %0d",i);')
        tb+=['end $display("PASS"); end endmodule']
        (wd/'test.v').write_text('\n'.join(dut+tb))
        for cmd in [['iverilog','-g2012','-s','tb','-o','sim','test.v',str(lib)],['vvp','sim']]:
            p=subprocess.run(cmd,cwd=wd,text=True,capture_output=True,timeout=timeout)
            if p.returncode or 'warning' in p.stderr.lower():raise RuntimeError((name,p.stderr[-1100:],p.stdout[-1100:]))
        assert p.stdout.strip()=='PASS'
    result=dict(case=name,vectors=len(stimuli),variants=','.join(paths),simulation='PASS',hash=digest)
    metadata.write_text(json.dumps(result))
    return result

def formal(names_to_test):
    rows=[]
    for name in names_to_test:
        proven={}
        for variant,candidate in files(name).items():
            mapped=variant.endswith('_gates')
            digest=hashlib.sha256(candidate.read_bytes()).hexdigest()
            key=(mapped,digest)
            if key not in proven:
                proven[key]=prove_auto(CASES/name/'tc.v',candidate,mapped)
            rows.append(dict(case=name,variant=variant,**proven[key],sha256=digest))
            print(name,variant,proven[key],flush=True)
    with (RESULTS/'formal.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader(); w.writerows(rows)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--formal',action='store_true')
    group=ap.add_mutually_exclusive_group()
    group.add_argument('--direct',action='store_true')
    group.add_argument('--selected',action='store_true',help='Check all distinct chosen gate netlists')
    ap.add_argument('-j',type=int,default=1)
    ap.add_argument('--ids',nargs='+')
    ap.add_argument('--split',choices=['pilot','holdout','both'],default='both')
    ap.add_argument('--wait',action='store_true')
    ap.add_argument('--force',action='store_true')
    args=ap.parse_args()
    ids=args.ids or (names('pilot')+names('holdout') if args.split=='both' else names(args.split))
    if args.formal:formal(ids);sys.exit(0)
    lib=cell_library()
    if args.j > 1:
        if args.wait:ap.error('Use -j 1 with --wait')
        from concurrent.futures import ThreadPoolExecutor
        def worker(n):
            return simulate(n, lib, args.force, direct=args.direct, selected=args.selected)
        with ThreadPoolExecutor(args.j) as pool:
            for count, result in enumerate(pool.map(worker, ids), 1):
                print(count,result['case'],result['variants'],result['vectors'],'PASS',flush=True)
        sys.exit(0)
    pending=list(ids); start=time.monotonic()
    while pending:
        valid=[n for n in pending if (STORE/n/'binding.json').exists()]
        if not valid:
            if not args.wait or time.monotonic()-start>1800:raise RuntimeError('Missing binding')
            time.sleep(3);continue
        for name in valid:
            result=simulate(name,lib,args.force,direct=args.direct,selected=args.selected)
            pending.remove(name)
            print(len(ids)-len(pending),name,result['variants'],result['vectors'],'PASS',flush=True)
