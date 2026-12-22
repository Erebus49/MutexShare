"""Compositional check for the two case_1551 maps; all cut wires are 8-bit words."""
from public_cec import E,V4,command,h
from pathlib import Path
from collections import Counter
import json,sys,csv,tempfile,subprocess,hashlib

def cut(path,src):
    blob=json.loads((path/(src+'.json')).read_text())
    mod=blob['modules']['tc']
    drivers={}
    groups={}
    def name_bits(n):return tuple(mod['netnames'][n]['bits'])
    def param(c,k):return int(c['parameters'][k],2)
    for name,c in mod['cells'].items():
        key=tuple(c['connections']['Y'])
        assert key not in drivers
        drivers[key]=(name,c)
        isprod=(c['type']=='$mul' or (c['type']=='$macc_v2' and param(c,'NPRODUCTS')>0))
        if not isprod:continue
        assert len(key)==8
        aliases=[n for n in ['out_2']+['w'+str(k) for k in range(29,43)] if n in mod['netnames'] and name_bits(n)==key]
        assert aliases
        groups[key]=min(aliases)
    assert len(set(groups.values()))==len(groups) in (8,14)
    def linear(word):
        if word in groups:return Counter({groups[word]:1})
        _,c=drivers[word];ports=c['connections']
        assert len(word)==8
        if c['type']=='$sub':
            assert len(ports['A'])==len(ports['B'])==8
            a=linear(tuple(ports['A']))
            a.subtract(linear(tuple(ports['B'])))
            return a
        assert c['type']=='$macc_v2' and param(c,'NPRODUCTS')==0 and param(c,'NADDENDS')==7
        assert len(ports['C'])==56 and param(c,'C_SIGNED')==0
        a=Counter()
        for i in range(7):
            assert (param(c,'C_WIDTHS')>>(16*i))&65535==8
            token=tuple(ports['C'][8*i:8*i+8])
            a[groups[token]]+=-1 if (param(c,'ADDEND_NEGATED')>>i)&1 else 1
        return a
    result={}
    for n in ['w43','w44']:
        word=name_bits(n)
        result[n]=dict(sorted(linear(word).items()))
        # Arbitrary, independent symbolic input for each of the two sums.
        del mod['cells'][drivers[word][0]]
        assert n not in mod['ports']
        mod['ports'][n]=dict(direction='input',bits=word)
    for word,name in groups.items():
        probe='probe_'+name
        assert probe not in mod['netnames'] and probe not in mod['ports']
        mod['netnames'][probe]=dict(hide_name=0,bits=word,attributes={})
        mod['ports'][probe]=dict(direction='output',bits=word)
    # Exclude circular reasoning: no product input can depend on a cut sum.
    support=set(name_bits('w43')+name_bits('w44'))
    while True:
        n=len(support)
        for c in mod['cells'].values():
            if any(t in support for k,v in c['connections'].items() if k!='Y' for t in v):
                support.update(c['connections']['Y'])
        if len(support)==n:break
    assert all(support.isdisjoint(prod) for prod in groups)
    (path/(src+'_cut.json')).write_text(json.dumps(blob))
    return result,len(groups)

def check(path,scene,ref,rtl_ref):
    s=(path/'run.ys').read_text()
    assert s.count('\ncolumn_products\n')==1 and s.count('\nabc -liberty')==1
    s=s.replace('\ncolumn_products\n','\nwrite_json before.json\nwrite_rtlil before.il\ncolumn_products\nwrite_rtlil after.il\n')
    s=s.replace('\nabc -liberty','\nwrite_verilog -noattr -noexpr pre.v\nabc -liberty')
    (path/'stages.ys').write_text(s)
    yos=[E/'local/bin/yosys','-QT']
    command(path,yos+['-m',E/'build/mutex_share.so','-m',E/'build/large_arith.so','-s','stages.ys'])
    assert h(path/'net.v')==ref and h(path/'candidate.v')==rtl_ref
    command(path,yos+['-p','read_verilog candidate.v; hierarchy -check -top tc; proc; opt_clean; check -assert; write_json candidate.json'])
    c,products=cut(path,'candidate')
    assert (c,products)==cut(path,'before')
    rd={'source':'read_verilog tc.v','rtl':'read_verilog candidate.v',
        'cut1':'read_json candidate_cut.json; opt_clean; check -assert',
        'cut2':'read_json before_cut.json; opt_clean; check -assert; maccmap',
        'before':'read_rtlil before.il; maccmap','after':'read_rtlil after.il; maccmap',
        'pre':'read_liberty -ignore_miss_func cells.lib; read_verilog -icells pre.v',
        'gate':'read_liberty -ignore_miss_func cells.lib; read_verilog net.v'}
    for stem,read in rd.items():
        ys=read+'; hierarchy -check -top tc; proc; flatten; opt -full; techmap; opt -full; check -assert; aigmap; clean -purge; write_aiger -symbols '+stem+'.aig'
        command(path,yos+['-p',ys])
    out={'case':'case_1551','scenario':scene,'net':ref,'rtl':rtl_ref,
         'products':products,'sums_mod_256':c,'abc_checks':{}}
    for a,b in [('cut1','cut2'),('before','after'),('after','pre'),('pre','gate'),('source','rtl')]:
        u,v=[(path/(p+'.aig')).read_bytes().split(b'\n',1)[0].decode().split() for p in (a,b)]
        assert u[2:5]==v[2:5] and int(u[3])==0
        if a=='cut1':assert int(u[2])==181 and int(u[4])==16+8*products
        else:assert int(u[2])==165 and int(u[4])==16
        log=command(path,['yosys-abc','-c',f'cec -T 70 -C 120000 {a}.aig {b}.aig'],100)
        assert 'Networks are equivalent' in log,(scene,a,b,log[-1000:])
        out['abc_checks'][a+'_'+b]='PASS'
        print(scene,a,b,'PASS',flush=True)
    return out

def one(scene,ref,rtl_ref):
    d=E/'cases/case/case_1551'
    with tempfile.TemporaryDirectory(dir=V4/'tmp') as folder:
        w=Path(folder)
        cmd=['bash',E/'run.sh','--rtl',d/'tc.v','--lib',E/'cases/lib/gscl45nm.lib','--out',w/'trial']
        if scene=='sdc':cmd+=['--sdc',d/'tc.sdc']
        command(w,cmd)
        assert h(w/'trial/net.v')==ref
        return check(w/'trial/work/flex',scene,ref,rtl_ref)
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Proof checker requires assertions')
    from concurrent.futures import ThreadPoolExecutor
    folder=Path(sys.argv[1])
    def proof(scene):
        with (folder/('scan-'+('wide' if scene=='sdc' else 'compact')+'.csv')).open() as f:
            rtl=next(r['rtl'] for r in csv.DictReader(f) if r['case']=='case_1551')
        with (folder/'public_cec.csv').open() as f:
            ref=next(r['net_sha256'] for r in csv.DictReader(f) if r['case']=='case_1551' and r['scenario']==scene)
        return one(scene,ref,rtl)
    with ThreadPoolExecutor(2) as pool:
        proofs=list(pool.map(proof,['sdc','free']))
    Path(sys.argv[2]).write_text(json.dumps(proofs,indent=2)+'\n')
