"""Produce a blocked, counterbalanced order using only public RTL size and category."""
from pathlib import Path
from collections import Counter,defaultdict
import json,random,re,sys
def prepare(root):
    blocks=defaultdict(list)
    for n in range(1,5001):
        case=f'case_{n:04d}'
        rtl=(root/case/'tc.v').read_bytes()
        kind=re.search(rb'^// operation: (\w+)',rtl,re.M)[1].decode()
        blocks[kind].append((len(rtl),case))
    assert {k:len(v) for k,v in blocks.items()}==dict(mul=1000,addsub=3000,addmul=500,muladd=500)
    rng=random.Random(241221)
    plan=[]
    for kind in sorted(blocks):
        a=sorted(blocks[kind],reverse=True)
        for i in range(0,len(a),4):
            flags=[(0,0),(0,1),(1,0),(1,1)]
            rng.shuffle(flags)
            for (size,case),(reverse_scene,reverse_order) in zip(a[i:i+4],flags):
                scenes=['sdc','free'][::(-1 if reverse_scene else 1)]
                order=['old','new'][::(-1 if reverse_order else 1)]
                plan.append(dict(case=case,kind=kind,bytes=size,scenes=scenes,first=order))
    for sc in ['sdc','free']:
        orders=Counter((t['kind'],t['first'][t['scenes'].index(sc)]) for t in plan)
        assert all(orders[k,'old']==orders[k,'new']==len(v)//2 for k,v in blocks.items())
    return sorted(plan,key=lambda t:-t['bytes'])
if __name__=='__main__':
    p=prepare(Path('cases/case'))
    with Path(sys.argv[1]).open('x') as f: json.dump(p,f,separators=(',',':'))
    print(len(p),Counter((t['scenes'][0],t['first'][0]) for t in p))
