"""Select one physical implementation per design, never combine two rows' metrics."""
import argparse, csv, statistics
from pathlib import Path
from collections import Counter
from variants import ROOT, MODES

def load(source):
    data={}
    with source.open() as file:
        for r in csv.DictReader(file):
            case,mode=r['case'],r['mode']
            rows=data.setdefault(case,{})
            if mode in rows:raise ValueError('duplicate '+case+' '+mode)
            for k in ['area','tns','worst_slack']:r[k]=float(r[k])
            assert r['area']>0 and r['tns']<=0
            rows[mode]=r
    assert data and all(set(v)==set(MODES) for v in data.values())
    return data

def feasible(b,r):
    return r['area']<=b['area'] and r['tns']>=b['tns']

def choose(rows,priority='area',modes=MODES):
    b=rows['base']
    valid=[rows[k] for k in modes if feasible(b,rows[k]) and
           (priority!='strict' or rows[k]['worst_slack']>=b['worst_slack'])]
    key=(lambda r:(-r['tns'],r['area'])) if priority=='tns' else (lambda r:(r['area'],-r['tns']))
    return min(valid,key=key)

def gains(b,r):
    return 100*(1-r['area']/b['area']),100*(1-r['tns']/b['tns']) if b['tns']<0 else None

def save(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader();w.writerows(rows)

def report(data,prefix):
    entries=[]
    variants=list(MODES[1:])+['native_fallback','without_late','area','tns','strict']
    for name,rows in data.items():
        b=rows['base']
        choices={m:rows[m] for m in MODES[1:]}
        choices['native_fallback']=choose(rows,modes=['base','native'])
        choices['without_late']=choose(rows,modes=[m for m in MODES if m!='late'])
        for method in ('area','tns','strict'):choices[method]=choose(rows,method)
        for policy,r in choices.items():
            area,tns=gains(b,r)
            entries.append(dict(case=name,policy=policy,chosen=r['mode'],area_pct=area,tns_pct=tns,
                                area_worse=int(r['area']>b['area']),tns_worse=int(r['tns']<b['tns']),
                                rejected=int(not feasible(b,r)),slack_worse=int(r['worst_slack']<b['worst_slack'])))
    summary=[]
    for policy in variants:
        rs=[r for r in entries if r['policy']==policy]
        count=Counter(r['chosen'] for r in rs)
        tns=[r['tns_pct'] for r in rs if r['tns_pct'] is not None]
        s=dict(policy=policy,n=len(rs),n_tns=len(tns),
               mean_area_pct=round(statistics.mean(r['area_pct'] for r in rs),6),
               mean_tns_pct=round(statistics.mean(tns),6) if tns else None,
               **{k:sum(r[k] for r in rs) for k in ['area_worse','tns_worse','rejected','slack_worse']},
               **{k:count[k] for k in MODES})
        if policy not in MODES:assert not s['rejected']
        summary.append(s)
        print(policy,len(rs),'area',s['mean_area_pct'],'|TNS|',s['mean_tns_pct'],'rejected',s['rejected'],dict(count))
    save(prefix.with_name(prefix.name+'_decisions.csv'),entries)
    save(prefix.with_name(prefix.name+'_summary.csv'),summary)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('csv',nargs='?',type=Path,default=ROOT/'reports/pilot.csv')
    a=ap.parse_args()
    report(load(a.csv),a.csv.with_suffix(''))
