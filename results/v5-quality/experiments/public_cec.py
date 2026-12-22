"""Read back V5 winners. Name-matched ABC combinational equivalence against raw RTL."""
from confirm import E,V5,h
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess,csv,tempfile,sys,json,os

def command(w,cmd,limit=100):
    p=subprocess.run(cmd,cwd=w,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=limit)
    if p.returncode:raise RuntimeError(p.stdout[-1000:])
    return p.stdout

def one(job):
    n,sc=job
    d=E/'cases'/'case'/n
    lib=E/'cases/lib/gscl45nm.lib'
    with tempfile.TemporaryDirectory(dir=V5/'tmp') as t:
        w=Path(t)
        (w/'source.v').symlink_to(d/'tc.v')
        (w/'cells.lib').symlink_to(lib)
        cmd=['bash',E/'run.sh','--rtl',d/'tc.v','--lib',lib,'--out',w/'final']
        if sc=='sdc':cmd+=['--sdc',d/'tc.sdc']
        command(w,cmd)
        rec=json.loads((w/'final/decision.json').read_bytes())
        assert rec['simulation']=='PASS' and 'base' not in rec['measurements']
        ref=h(w/'final/work'/rec['chosen']/'net.v')
        assert h(w/'final/net.v')==ref,(n,sc,ref,h(w/'final/net.v'))
        for name,read in [('gold','read_verilog source.v; '),('gate','read_liberty -ignore_miss_func cells.lib; read_verilog final/net.v; '),('rtl','read_verilog final/candidate.v; ')]:
            script=read+'hierarchy -check -top tc; proc; flatten; opt -full; techmap; opt -full; check -assert; aigmap; clean -purge; write_aiger -symbols '+name+'.aig'
            command(w,[E/'local/bin/yosys','-QT','-p',script])
        def cec(name):
            try:
                log=command(w,['yosys-abc','-c',f'cec -T 25 -C 120000 gold.aig {name}.aig'],40)
            except subprocess.TimeoutExpired:
                return 'TIMEOUT'
            if 'Networks are equivalent' in log:return 'PASS'
            if 'NOT EQUIVALENT' in log.upper():raise RuntimeError((n,sc,name,log))
            print(n,sc,name,log[-500:],flush=True)
            return 'UNPROVED'
        g=(w/'gold.aig').read_bytes().split(b'\n',1)[0].decode().split()
        for item in ['gate','rtl']:
            m=(w/(item+'.aig')).read_bytes().split(b'\n',1)[0].decode().split()
            assert g[2:5]==m[2:5] and int(g[3])==0
        rtl=cec('rtl')
        gate=cec('gate')
        print(n,sc,rtl,gate,flush=True)
        return dict(case=n,scenario=sc,net_sha256=ref,inputs=g[2],outputs=g[4],
                    route=rec['chosen'],rtl_cec=rtl,gate_cec=gate)

if __name__=='__main__':
    assert __debug__
    targets=[(f'case_{i:04d}',sc) for i in (26,69,1271,1533,2150,2255) for sc in ('sdc','free')]
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(one,targets))
    with (V5/'reports/public_cec.csv').open('w') as f:
        wr=csv.DictWriter(f,fieldnames=list(results[0]),lineterminator='\n')
        wr.writeheader();wr.writerows(results)
    print(len(results),'public scenarios,',sum(r['rtl_cec']=='PASS' for r in results),'RTL proofs,',sum(r['gate_cec']=='PASS' for r in results),'gate proofs')
