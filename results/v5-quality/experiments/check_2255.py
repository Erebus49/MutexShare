"""Retry the two direct CEC timeouts with alternative Yosys arithmetic lowering."""
from public_cec import command,h,E,V5
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import tempfile,hashlib,csv,json
def run(w):
    src=E/'cases/case/case_2255'
    for dest,ref in [('source.v',src/'tc.v'),('cells.lib',E/'cases/lib/gscl45nm.lib')]:
        (w/dest).symlink_to(ref)
    data=dict(case='case_2255',source=hashlib.sha256((src/'tc.v').read_bytes()).hexdigest(),net={},checks={},sizes={})
    with (V5/'reports/raw/public_cec.csv').open() as f:
        refs={r['scenario']:r for r in csv.DictReader(f) if r['case']=='case_2255'}
    for sc in ('sdc','free'):
        args=['bash',E/'run.sh','--rtl',src/'tc.v','--lib',E/'cases/lib/gscl45nm.lib','--out',w/sc]
        if sc=='sdc':args+=['--sdc',src/'tc.sdc']
        command(w,args)
        data['net'][sc]=h(w/sc/'net.v')
        assert data['net'][sc]==refs[sc]['net_sha256']
    # Both references start at the original RTL. Neither loads custom plugins.
    scripts={'standard':'read_verilog source.v; hierarchy -check -top tc; proc; opt_clean; opt_clean; check -assert; synth -top tc -noabc',
             'arithmetic':'read_verilog source.v; hierarchy -check -top tc; proc; opt_clean; alumacc; maccmap'}
    for sc in ('sdc','free'):
        scripts[sc]='read_liberty -ignore_miss_func cells.lib; read_verilog '+sc+'/net.v'
    for name,read in scripts.items():
        cmd=read+'; hierarchy -check -top tc; proc; flatten; opt -full; techmap; opt -full; check -assert; aigmap; clean -purge; write_aiger -symbols '+name+'.aig'
        command(w,[E/'local/bin/yosys','-QT','-p',cmd])
        p=w/(name+'.aig')
        hdr=p.read_bytes().split(b'\n',1)[0].decode().split()
        assert hdr[2:5]==['1429','0','224']
        data['sizes'][name]=hdr[1:]
    def prove(pair):
        a,b=pair
        msg=command(w,['yosys-abc','-c',f'cec -T 90 -C 150000 {a}.aig {b}.aig'],120)
        assert 'Networks are equivalent' in msg,(pair,msg[-600:])
        print('PASS',a,b,flush=True)
        return a+'_'+b
    jobs=[(ref,s) for ref in ('standard','arithmetic') for s in ('sdc','free')]+[('sdc','free')]
    with ThreadPoolExecutor(2) as pool:
        for key in pool.map(prove,jobs):data['checks'][key]='PASS'
    (V5/'reports/raw/proof2255.json').write_text(json.dumps(data,indent=2)+'\n')
if __name__=='__main__':
    if not __debug__:raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory(dir=V5/'tmp') as temp:run(Path(temp))
