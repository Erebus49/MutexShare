"""Inspect library instances and pin slacks, then tabulate the original and selected networks."""
from pathlib import Path
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import argparse
import csv
import hashlib
import json
import re
import statistics
from large_map import ROOT,STORE,names,read,OUT
from large_policy import FINAL, POLICIES, choose_large, admissible, gains
from analyze import save,choose

FIELDS=('area','tns','worst_slack')
REF=ROOT/'build/scale/reference'
TRAIN_EXTRA=('pack_native','pack_partial','pack_booth_native','pack_tree_native','pack_tree_partial','pack_tree_guard')


def csvrows(key):
    with (OUT/(key+'.csv')).open() as f:return list(csv.DictReader(f))


def audit(job):
    name,m,lib=job
    d=STORE/name/m
    r=read(d/'metrics.json')
    gate=(d/'net.v').read_bytes()
    counts=Counter(re.findall(rb'^  (\S+) \S+ \($',gate,re.M))
    assert set(counts)<=lib.keys() and counts,(d,set(counts)-lib.keys())
    cost=sum(lib[k]*n for k,n in counts.items())
    total=int(re.findall(r'Number of cells:\s+(\d+)',(d/'synth.log').read_text())[-1])
    assert sum(counts.values())==total,(d,sum(counts.values()),total)
    assert abs(cost-r['area'])<.001,(d,cost,r['area'])
    timing=read(d/'timing.json')
    ports=re.findall(rb'^  output (?:\[(\d+):0\] )?(\w+);$',gate,re.M)
    expected={p.decode()+('['+str(i)+']' if w else '') for w,p in ports for i in range(int(w or 0)+1)}
    assert expected==set(timing),(d,len(expected),len(timing))
    tns=sum(min(0,v[1]) for v in timing.values())
    w=min(v[1] for v in timing.values())
    assert abs(w-r['worst_slack'])<.00001 and abs(tns-r['tns'])<.001+abs(tns)*2e-6,(d,tns,r,w)
    return dict(case=name,mode=m,instances=total,full=counts[b'FAX1'],half=counts[b'HAX1'],
        summed_area=round(cost,5),endpoint_count=len(timing),summed_tns=round(tns,6),worst_slack=w,
        sha256=hashlib.sha256(gate).hexdigest())


def collect(jobs):
    cells=(ROOT/'cases/lib/gscl45nm.lib').read_bytes()
    lib={k:float(x) for k,x in re.findall(rb'(?m)^cell \((\w+)\) \{\s+(?:cell_footprint\s*:[^;]+;\s+)?area : ([\d.]+);',cells)}
    assert lib[b'FAX1']>0 and lib[b'HAX1']>0
    with ThreadPoolExecutor(jobs) as pool:
        checked=list(pool.map(audit,[(n,m,lib) for n in names('top100') for m in FINAL]))
    save(OUT/'audit.csv',checked)
    print('Audited',len(checked),'netlists and',sum(r['endpoint_count'] for r in checked),'endpoints')
    rows=[];trials=[]
    for n in names('top100'):
        ref=read(REF/n/'row.json')
        trials.extend(ref['trials'].values())
        modes=dict(ref['metrics'])
        for m in FINAL+(TRAIN_EXTRA if n in names('train') else ()):
            modes[m]=read(STORE/n/m/'metrics.json')
        for m,r in modes.items():
            assert n==r['case'] and m==r['mode']
            rows.append(dict(case=n,mode=m,**{k:r[k] for k in FIELDS},seconds=r.get('seconds','')))
    save(OUT/'measurements.csv',rows)
    save(OUT/'v2_trials.csv',trials)


def aggregate(require_sim):
    cohorts={g:names(g) for g in ('train','test','top100')}
    assert not set(cohorts['train']) & set(cohorts['test'])
    assert len(cohorts['test'])==len(cohorts['train'])==50
    assert set(cohorts['train']+cohorts['test'])==set(cohorts['top100'])
    allbase=csvrows('base_all')
    assert len(allbase)==5000 and [r['case'] for r in allbase[:100]]==cohorts['top100']
    assert all(float(r['area'])>=float(s['area']) for r,s in zip(allbase,allbase[1:]))
    baseline={r['case']:r for r in allbase[:100]}
    if require_sim:
        for group in ('train','test'):
            checks=csvrows('bits_'+group)
            assert sorted(r['case'] for r in checks)==sorted(cohorts[group])
            for r in checks:
                assert r['simulation']=='PASS'
                assert set(r['variants'].split(','))=={m+'_'+s for m in FINAL for s in ('rtl','gates')}
            print(group,'vectors',sum(int(r['vectors']) for r in checks))
    data=defaultdict(dict)
    for r in csvrows('measurements'):
        for k in FIELDS:r[k]=float(r[k])
        assert r['area']>0 and r['tns']<=0
        assert r['mode'] not in data[r['case']]
        data[r['case']][r['mode']]=r
    assert set(data)==set(baseline)
    checks=csvrows('audit')
    assert len(checks)==300 and {(r['case'],r['mode']) for r in checks}=={(n,m) for n in baseline for m in FINAL}
    for chk in checks:
        r=data[chk['case']][chk['mode']]
        assert abs(float(chk['summed_area'])-r['area'])<.001
        assert abs(float(chk['summed_tns'])-r['tns'])<.001+abs(r['tns'])*2e-6
        assert abs(float(chk['worst_slack'])-r['worst_slack'])<.00001
    details=[];summary=[];by_kind=[]
    for n,vals in data.items():
        b=vals['base'];ref=baseline[n]
        assert b['tns']<0 and all(abs(float(ref[k])-b[k])<1e-5 for k in FIELDS),(n,ref,b)
        old=[m for m in vals if m not in FINAL+TRAIN_EXTRA]
        options={'v2_'+p:choose(vals,p,old) for p in ('tns','area','strict')}
        options.update({p:choose_large(b,vals,p) for p in POLICIES})
        for strategy,r in options.items():
            a,t=gains(b,r)
            if strategy in POLICIES:assert admissible(b,r)
            details.append(dict(case=n,kind=ref['kind'],rank=int(ref['rank_area']),
                group='train' if n in cohorts['train'] else 'test',policy=strategy,chosen=r['mode'],
                **{k:r[k] for k in FIELDS},area_pct=round(a,8),tns_pct=round(t,8),
                worst_change=round(r['worst_slack']-b['worst_slack'],6)))
    def mean(rows,k):return round(statistics.mean(r[k] for r in rows),6)
    for g in cohorts:
        for policy in ('v2_tns','v2_area','v2_strict')+POLICIES:
            rs=[r for r in details if r['case'] in cohorts[g] and r['policy']==policy]
            assert len(rs)==len(cohorts[g])
            def ratio(k):
                return round(100*(1-sum(r[k] for r in rs)/sum(data[r['case']]['base'][k] for r in rs)),6)
            count=Counter(r['chosen'] for r in rs)
            row=dict(group=g,policy=policy,n=len(rs),area_pct=mean(rs,'area_pct'),tns_pct=mean(rs,'tns_pct'),
                sum_area_pct=ratio('area'),sum_tns_pct=ratio('tns'),worst_change_ns=mean(rs,'worst_change'),
                worse_area=sum(r['area_pct']<0 for r in rs),worse_tns=sum(r['tns_pct']<0 for r in rs),
                worse_slack=sum(r['worst_change']<0 for r in rs),fallback=count['base'],
                both_over30=sum(min(r['area_pct'],r['tns_pct'])>30 for r in rs),
                **{m:count[m] for m in FINAL})
            summary.append(row)
            print(g,policy,row['area_pct'],row['tns_pct'],'worst-',row['worse_slack'],'fallback',row['fallback'],'both>30',row['both_over30'])
            for kind in sorted({r['kind'] for r in rs}):
                sel=[r for r in rs if r['kind']==kind]
                by_kind.append(dict(group=g,policy=policy,kind=kind,n=len(sel),area_pct=mean(sel,'area_pct'),tns_pct=mean(sel,'tns_pct')))
    save(OUT/'decisions.csv',details)
    save(OUT/'summary.csv',summary)
    save(OUT/'by_kind.csv',by_kind)
    ablation=[]
    for m in TRAIN_EXTRA+FINAL:
        rs=[data[n][m] for n in cohorts['train']]
        vs=[gains(data[r['case']]['base'],r) for r in rs]
        ablation.append(dict(mode=m,n=len(rs),area_pct=round(statistics.mean(a for a,t in vs),6),
            tns_pct=round(statistics.mean(t for a,t in vs),6),worse_tns=sum(t<0 for a,t in vs),
            failed_screen=sum(not admissible(data[r['case']]['base'],r) for r in rs)))
    save(OUT/'train_ablation.csv',ablation)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('-j',type=int,default=4)
    p.add_argument('--from-csv',action='store_true')
    p.add_argument('--before-sim',action='store_true',help='provisional counts while the independent simulations run')
    args=p.parse_args()
    if not args.from_csv:collect(args.j)
    aggregate(not args.before_sim)
