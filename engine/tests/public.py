"""Independently simulate the native pass's exported RTL against each original."""
import argparse, csv, re, subprocess, sys, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from vectors import Graph, vectors
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from variants import ROOT, CASES, YOSYS, PLUGIN, MODES, command, sample

def batch(entries,mode):
    tests=[]; result=[]; variants=[mode]; count=64
    with tempfile.TemporaryDirectory() as t:
        wd=Path(t)
        script=[]
        for name in entries:
            (wd/(name+'.v')).symlink_to(CASES/name/'tc.v')
            script.append(f'read_verilog {name}.v; hierarchy -top tc; proc; opt_clean; '+
                          command(name,mode)+'opt_clean; check -assert; '+
                          f'rename tc {name}_{mode}; write_verilog -noattr {name}.out.v; design -reset')
        (wd/'run.ys').write_text('\n'.join(script)+'\n')
        p=subprocess.run([YOSYS,'-Q','-T','-m',PLUGIN,'-s','run.ys'],cwd=wd,
                         stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
        lines=re.findall(r'^mutex_share .*? (regions=.*)$',p.stdout,re.M)
        if p.returncode or len(lines)!=len(entries):raise RuntimeError(p.stdout[-1800:])
        counts={n:{k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',line)} for n,line in zip(entries,lines)}
        for name in entries:
            src=(CASES/name/'tc.v').read_text()
            g=Graph(src)
            assert len(g.ins)+len(g.outs)==len(re.findall(r'^\s*(?:input|output) ',src,re.M))
            vv=list(vectors(g,name,count))
            (wd/(name+'.mem')).write_text(''.join(f'{v:x}\n' for v in vv))
            result.append(dict(case=name,vectors=len(vv),**counts[name],simulation='PASS'))
            for v in ['base',*variants]:
                rtl=src if v=='base' else (wd/(name+'.out.v')).read_text()
                tests.append(rtl.replace('module tc (','module '+name+'_'+v+' (',1) if v=='base' else rtl)
            ibits=sum(g.w[x] for x in g.ins)
            obits=sum(g.w[x] for x in g.outs)
            tests.append(f'module tb_{name}; reg [{ibits-1}:0] mem [0:{len(vv)-1}]; integer i;')
            for n in g.ins:
                tests.append(f'reg [{g.w[n]-1}:0] {n};')
            for v in ['base',*variants]:
                for x in g.outs:
                    tests.append(f'wire [{g.w[x]-1}:0] {v}_{x};')
                connections=[f'.{x}({x})' for x in g.ins]+[f'.{x}({v}_{x})' for x in g.outs]
                tests.append(f'{name}_{v} u_{v}('+','.join(connections)+');')
                tests.append(f'wire [{obits-1}:0] y_{v} = {{'+','.join(v+'_'+x for x in g.outs)+'};')
            tests.append(f'initial begin $readmemh("{name}.mem",mem); for(i=0; i<{len(vv)}; i=i+1) begin')
            tests.append('{'+','.join(g.ins)+'}=mem[i]; #1;')
            for v in variants:
                tests.append(f'if ((^y_base === 1\'bx) || (y_base !== y_{v})) $fatal(1,"{name} {v} mismatch %0d",i);')
            tests.append(f'end $display("PASS {name}"); end endmodule')
        (wd/'tb.v').write_text('\n'.join(tests))
        for cmd in [['iverilog','-g2012','-o','sim','tb.v'],['vvp','sim']]:
            p=subprocess.run(cmd,cwd=t,capture_output=True,text=True,timeout=120)
            if p.returncode or 'warning' in p.stderr.lower():
                raise RuntimeError((p.stderr+p.stdout)[-2000:])
        assert sorted(p.stdout.splitlines())==sorted('PASS '+e for e in entries)
    return result

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('-j',type=int,default=3)
    ap.add_argument('--mode',choices=MODES[1:],default='native')
    ap.add_argument('--pilot',action='store_true')
    ap.add_argument('--ids',nargs='+')
    args=ap.parse_args()
    ids=args.ids or (sample() if args.pilot else sorted(p.parent.name for p in CASES.glob('case_*/tc.v')))
    assert ids and all(re.fullmatch('case_[0-9]{4}',n) for n in ids)
    scope='custom' if args.ids else 'pilot' if args.pilot else 'full'
    chunks=[ids[i:i+16] for i in range(0,len(ids),16)]
    path=ROOT/'reports'/('simulation_'+args.mode+'_'+scope+'.csv')
    vec=changed=cross=done=0
    with path.open('w') as out, ThreadPoolExecutor(args.j) as pool:
        for group in pool.map(lambda b:batch(b,args.mode),chunks):
            if not done:
                wr=csv.DictWriter(out,fieldnames=list(group[0]),lineterminator='\n')
                wr.writeheader()
            for row in group:
                wr.writerow(row)
                done+=1
                vec+=row['vectors']
                changed+=int(row['rewritten']>0)
                cross+=int(row['cross']>0)
            out.flush()
            print(args.mode,done,'passed,',vec,'vectors,',changed,'rewritten,',cross,'cross',flush=True)
    assert done==len(ids)
