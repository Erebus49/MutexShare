"""Prove small fixed-width multipliers, fused sums, truncations and product trees."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import csv
import re
import subprocess
import tempfile
from mapped import ROOT,prove

LIB=ROOT/'cases/lib/gscl45nm.lib'
PASS=ROOT/'build/large_arith.so'


def variants():
    for sign in (False,True):
        for a,b in [(2,2),(3,2),(2,4),(3,4),(4,3),(4,4),(5,3),(4,5)]:
            for width in (max(a,b),a+b,a+b+2):
                for op in ('a*b','c-a*b','a*b+c'):
                    yield sign,a,b,width,op
        for w in (3,5,8):
            yield sign,2,2,w,'a*b*c*d'
        yield sign,3,2,8,'a*b-c*d'
        yield sign,3,2,9,'narrow*c*d'


def check(test):
    ripple,(sign,a,b,width,op)=test
    signed='signed' if sign else ''
    source=f'''module tc(input {signed} [{a-1}:0] a,c, input {signed} [{b-1}:0] b,d,output [{width-1}:0] y);
wire {signed} [2:0] narrow = a*b;
assign y={op};
endmodule
'''
    with tempfile.TemporaryDirectory() as tmp:
        wd=Path(tmp)
        orig=wd/'source.v'; gate=wd/'net.v'
        orig.write_text(source)
        (wd/'cells.lib').symlink_to(LIB)
        ys=('read_verilog source.v; hierarchy -check -top tc; proc; opt_clean; balance_products; '
            'opt_clean; synth -top tc -noabc -run :fine; opt -fast -full; memory_map; opt -full; '
            f'scratchpad -set mutex.ripple {ripple}; scratchpad -set mutex.short_products 1; column_products; maccmap; opt -full; read_liberty -lib -ignore_miss_func cells.lib; '
            'pack_compressors; opt_clean; techmap; opt -fast; check -assert; '
            'write_verilog -simple-lhs -noattr net.v')
        pr=subprocess.run([ROOT/'local/bin/yosys','-QT','-m',PASS,'-p',ys],cwd=wd,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=45)
        if pr.returncode:raise RuntimeError((test,pr.stdout[-1100:]))
        count=int(re.search(r'Direct short products: (\d+)',pr.stdout)[1])
        trees=int(re.search(r'Balanced (\d+) product trees',pr.stdout)[1])
        if op=='a*b*c*d':assert trees,(source,pr.stdout[:800])
        try:nv,nc=prove(orig,gate,True)
        except Exception as exc:raise RuntimeError(source) from exc
        return dict(ripple=ripple,signed=int(sign),a=a,b=b,width=width,expression=op,columns=count,trees=trees,
                    variables=nv,clauses=nc,status='PASS')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('-j',type=int,default=4)
    args=p.parse_args()
    with ThreadPoolExecutor(args.j) as pool:
        rows=list(pool.map(check,((r,v) for r in (0,1) for v in variants())))
    assert all(r['columns'] for r in rows)
    assert all(any(r['columns'] for r in rows if r['signed']==s) for s in (0,1))
    path=ROOT/'reports/short_formal.csv'
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w') as f:
        wr=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        wr.writeheader();wr.writerows(rows)
    print('PASS',len(rows),'SAT miters,',sum(r['columns']>0 for r in rows),'exercised column_products')
