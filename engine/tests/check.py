"""SAT miters + structure assertions. Uses the locally built Yosys and pass."""
import csv, json, re, subprocess, tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TESTS=[
    # top, options, expected number of removed arithmetic results, expected cross count
    ('dual','',3,1), ('dual','-private',0,0), ('dual','-late s',0,0),
    ('external_use','',0,0), ('kept','',0,0), ('sub_tree','',3,0),
    ('case_default','',2,0), ('case_default','-late mode',0,0),
    ('signed_mul','',2,0), ('narrow','',2,0), ('mixed_groups','',4,0),
    ('later_use','',4,0), ('mixed_groups','-guard',0,0),
    ('case_4115','',None,1), ('case_4115','-private',None,0),
    ('case_4115','-guard',0,0),
]

def one(name,opts,moved,cross):
    top='tc' if re.fullmatch('case_[0-9]+',name) else name
    src=ROOT/'cases'/'case'/name/'tc.v' if top=='tc' else ROOT/'tests'/'fixtures.v'
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)
        (path/'in.v').write_text(src.read_text())
        script=(f'read_verilog in.v; hierarchy -top {top}; proc; opt_clean; check -assert; '
                f'copy {top} gold; mutex_share {opts} {top}; opt_clean; check -assert; '
                f'write_json pair.json; miter -equiv -flatten gold {top} miter; '
                'hierarchy -top miter; opt -full; check -assert; '
                'sat -verify -prove trigger 0 -timeout 45 miter')
        p=subprocess.run([ROOT/'local/bin/yosys','-Q','-T','-m',ROOT/'build/mutex_share.so',
                          '-p',script],cwd=tmp,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
        if p.returncode!=0 or 'no model found: SUCCESS' not in p.stdout:
            raise RuntimeError(f'{name} {opts} failed\n'+p.stdout[-1800:])
        fields=re.findall(r'^mutex_share .*?regions=(.*)$',p.stdout,re.M)
        assert len(fields)==1,fields
        counters={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)','regions='+fields[0])}
        mods=json.loads((path/'pair.json').read_text())['modules']
        def arith(key):
            return sum(c['type'] in ('$add','$mul','$sub') for c in mods[key]['cells'].values())
        before,after=arith('gold'),arith(top)
        if moved is not None:assert counters['moved']==moved,(name,opts,counters)
        assert counters['cross']==cross,(name,opts,counters)
        if '-late' in opts:assert counters['late']>0,counters
        if moved==0:assert before==after,(before,after)
        else:assert before>after,(before,after)
        if name=='dual' and opts=='':assert (before,after)==(3,2)
        return dict(test=name,options=opts or 'default',old_ops=before,new_ops=after,**counters,sat='PASS')

def main():
    data=[]
    for test in TESTS:
        r=one(*test)
        print(r['test'],r['options'],r['old_ops'],'->',r['new_ops'],'cross',r['cross'],r['sat'],flush=True)
        data.append(r)
    with (ROOT/'reports/formal.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n')
        w.writeheader();w.writerows(data)
if __name__=='__main__':main()
