"""Stable case selection and pass arguments for the public benchmark."""
import hashlib, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CASES=ROOT/'cases/case'
YOSYS=ROOT/'local/bin/yosys'
PLUGIN=ROOT/'build/mutex_share.so'
MODES=('base','native','guard','private','late')

def sample():
    groups={}
    for p in sorted(CASES.glob('case_*/tc.v')):
        key=re.search(r'// operation: (\w+)',p.read_text())[1]
        groups.setdefault(key,[]).append(p.parent.name)
    assert sorted(map(len,groups.values()))==[500,500,1000,3000]
    def rank(name):
        return hashlib.sha256(('mutex-pilot-v1/'+name).encode()).digest()
    return sorted(n for ns in groups.values() for n in sorted(ns,key=rank)[:len(ns)//50])

def command(name,mode):
    if mode=='base':return ''
    args={'guard':' -guard','native':'','private':' -private','late':''}[mode]
    if mode=='late':
        # Only for the public generator's SDC format, including sel_k[bit].
        # Conservatively preserve the entire selector if any bit is late.
        text=(CASES/name/'tc.sdc').read_text()
        delays=re.findall(r'set_input_delay\s+([\d.]+)\s+-clock vclk \[get_ports (sel_\d+)',text)
        if not delays:raise ValueError(name+' missing selector delays')
        frozen=sorted({wire for delay,wire in delays if float(delay)>=0.30})
        args=''.join(' -late '+w for w in frozen)
    return 'mutex_share'+args+'; '
