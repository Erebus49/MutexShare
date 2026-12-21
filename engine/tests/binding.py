"""Verify the two HiGHS objectives and union areas against small brute-force models."""
import itertools,random,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from cone_mip import Binding,predict
rng=random.Random(6091)
for it in range(100):
    n=rng.randint(2,5)
    options=[dict(costs={i:rng.randint(1,12) for i in range(1,1<<n) if i.bit_count()==1 or rng.random()<.22},
                  loss=[rng.randint(0,10) for _ in range(n)]) for _ in range(3)]
    model=Binding(options)
    for priority in ('area','tns'):
        actual,status=model.optimize(priority,2.0)
        def score(vec):
            # Recompute the set of charged resources without the production helper.
            seen=set()
            t=0.
            for i,o in enumerate(vec):
                for support in options[o]['costs']:
                    if (1<<i)&support:seen.add((o,support))
                t+=options[o]['loss'][i]
            a=sum(options[v]['costs'][g] for v,g in seen)
            assert (a,t)==predict(options,vec)
            if a>model.A or t>model.T:return float('inf')
            return a/model.A+1e-5*t/max(1,model.T) if priority=='area' else t/max(1,model.T)+1e-5*a/model.A
        best=min(map(score,itertools.product(range(3),repeat=n)))
        assert status==7 and abs(best-score(actual))<1e-7,(it,priority,status,best,score(actual))
print('PASS: 100 instances, both objectives against exhaustive enumeration')
