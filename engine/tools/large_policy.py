"""Select from current measurements only. Inputs never include a reference."""
from math import isfinite
MODES=('arrival','guard','native','flex')
def choose(rows,constrained):
    if set(rows)!=set(MODES):
        raise ValueError('Expected exactly four V5 candidates')
    options=[rows[k] for k in MODES]
    def metrics(r):
        return (r['area'],-r['tns'],-r['worst_slack']) if constrained else (r['area'],)
    for k,r in zip(MODES,options):
        if k!=r['mode'] or not all(map(isfinite, metrics(r))) or r['area']<=0:
            raise ValueError('Bad measurements')
    def dominates(r,q):
        x,y=metrics(r),metrics(q)
        return x!=y and all(i<=j for i,j in zip(x,y))
    front=[q for q in options if not any(dominates(r,q) for r in options)]
    def key(r):
        if not constrained:return (r['area'],)
        a,t,w=metrics(r)
        return ((.001+t)*a**.25,w,a)
    return min(front,key=key),[r['mode'] for r in front]
