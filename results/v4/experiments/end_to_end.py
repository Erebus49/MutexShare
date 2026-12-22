"""Prove the complete flex route including ABC on small structural tests."""
from pathlib import Path
import csv,sys,tempfile
from concurrent.futures import ThreadPoolExecutor
from structural import tests,E,V4

sys.path[:0]=[str(E/'tools/submission'),str(E/'tests')]
from mapflow import flow
from mapped import prove

def run(test):
    (name,body,_,_),scene=test
    with tempfile.TemporaryDirectory(dir=V4/'tmp') as temp:
        w=Path(temp)
        src=w/'src.v'
        src.write_text('module tc(input [2:0] a,b,c,d,input s,t, output [5:0] y,z);'+body+'endmodule\n')
        sdc=None
        if scene=='sdc':
            sdc=w/'input.sdc'
            sdc.write_text('create_clock -name vclk -period 1.0\n'
                           'set_input_delay 0.2 -clock vclk [all_inputs]\n'
                           'set_output_delay 0.2 -clock vclk [all_outputs]\n')
        d=w/'impl'
        r=flow('flex',d,src,E/'cases/lib/gscl45nm.lib',sdc)
        nv,nc=prove(src,d/'net.v',True)
        return dict(test=name,scenario=scene,route=r['route'],saved=r.get('saved',0),
                    short=r.get('short',0),variables=nv,clauses=nc,status='PASS')

if __name__=='__main__':
    with ThreadPoolExecutor(3) as pool:
        res=list(pool.map(run,((test,sc) for test in tests for sc in ('sdc','free'))))
    assert len(res)==len(tests)*2 and any(r['saved'] for r in res) and any(r['short'] for r in res)
    with (V4/'reports/end_to_end.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=list(res[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(res)
    print('PASS',len(res),'mapped SAT miters,',sum(r['saved']>0 for r in res),'with binding,',sum(r['short']>0 for r in res),'with direct lowering')
