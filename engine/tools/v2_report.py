"""Recompute the separate development and holdout tables from measurements."""
from collections import Counter,defaultdict
import csv,json,sys,re,argparse,random,statistics,math
from pathlib import Path
from variants import ROOT,CASES,MODES
from analyze import choose,feasible,gains,save
from v2_flow import STORE,RESULTS,names
OLD=tuple(MODES)
DIRECT=OLD+('timed','partial')
# Match the order of v2_choose and selected_gates when two solutions tie exactly.
FULL=DIRECT+('mix_tns','mix_area')
STEPLIST={'original':OLD,'add_timed':OLD+('timed',),'add_partial':OLD+('partial',),'both':DIRECT,'with_mip':FULL}

def read(path):return json.loads(path.read_text())
def csvrows(path):
    with path.open() as f:return list(csv.DictReader(f))

def collect(split):
    ids=names(split)
    raw=[];mips=[];checks=[]
    expected={(r['case'],r['mode']):r for r in csvrows(ROOT/'reports/pilot.csv')}
    for n in ids:
        d=STORE/n
        kind=re.search(r'// operation: (\w+)',(CASES/n/'tc.v').read_text())[1]
        docs=read(d/'binding.json')
        validated=read(d/'verified.json')
        assert validated['simulation']=='PASS'
        direct=read(d/'direct_verified.json')
        assert direct['case']==validated['case']==n and direct['simulation']=='PASS'
        assert set(direct['variants'].split(','))==set(DIRECT) and direct['vectors']==validated['vectors']
        selected=read(d/'selected_verified.json')
        assert selected['case']==n and selected['vectors']==direct['vectors'] and selected['simulation']=='PASS'
        checks.append({**validated,'all_direct_rtl':direct['simulation'],'direct_hash':direct['hash'],
                       'chosen_netlists':selected['variants'],'chosen_check':selected['simulation'],
                       'chosen_hash':selected['hash']})
        modes=list(DIRECT)
        for key,v in docs.items():
            assert v['priority']==key and v['status'] in (7,13),v
            assert abs(v['area']-v['area_est'])<.001
            baseline=read(d/'base/metrics.json')
            assert v['area_est']<=baseline['area']+.001 and v['tns_est']>=baseline['tns']-.002-abs(baseline['tns'])*2e-6
            if v['mixed']:
                modes.append(v['mode'])
                for suffix in ('_rtl','_gates'):assert v['mode']+suffix in validated['variants'].split(',')
            assert v['columns']>0 and v['rows']>0
            actual=read(d/v['mode']/'metrics.json')
            assert all(abs(v[k]-actual[k])<1e-6 for k in ['area','tns','worst_slack'])
            assert len(v['modes'].split(','))==v['slices']
            mips.append(v)
        assert {'timed','partial'}<=set(validated['variants'].split(','))
        for m in modes:
            r=read(d/m/'metrics.json')
            assert n==r['case'] and m==r['mode'] and r['tns']<=0 and r['area']>0
            if split=='pilot' and m in OLD:
                ref=expected[n,m]
                for f in ['area','tns','worst_slack']:
                    assert abs(float(ref[f])-r[f])<1e-5,(n,m,f,r[f],ref[f])
            raw.append(dict(case=n,kind=kind,mode=m,area=r['area'],tns=r['tns'],worst_slack=r['worst_slack']))
    save(RESULTS/(split+'_raw.csv'),raw)
    save(RESULTS/(split+'_mip.csv'),mips)
    save(RESULTS/(split+'_verified.csv'),checks)

def analyze(split):
    data=defaultdict(dict)
    for r in csvrows(RESULTS/(split+'_raw.csv')):
        for field in ['area','tns','worst_slack']:r[field]=float(r[field])
        assert r['mode'] not in data[r['case']]
        data[r['case']][r['mode']]=r
    assert set(data)==set(names(split))
    trials=csvrows(RESULTS/(split+'_mip.csv'))
    assert len(trials)==len(names(split))*2
    assert {(r['case'],r['priority']) for r in trials}=={(n,p) for n in data for p in ('area','tns')}
    for r in trials:
        measured=data[r['case']][r['mode']]
        assert int(r['status']) in (7,13)
        assert all(abs(float(r[k])-measured[k])<1e-6 for k in ('area','tns','worst_slack'))
        assert abs(float(r['area_est'])-measured['area'])<.001
        assert int(r['slices'])==len(r['modes'].split(','))
    checks=csvrows(RESULTS/(split+'_verified.csv'))
    assert len(checks)==len(data) and {r['case'] for r in checks}==set(data)
    for check in checks:
        vals = data[check['case']]
        assert all(check[k]=='PASS' for k in ('all_direct_rtl','chosen_check','simulation'))
        chosen={choose(vals,pr,list(vals))['mode'] for pr in ('area','tns','strict')}
        assert chosen==set(check['chosen_netlists'].split(',')), check['case']
    print(split,'samples',len(data),'vectors',sum(int(r['vectors']) for r in checks))
    print('solver status',Counter(r['status'] for r in trials),'mixed',sum(int(r['mixed']) for r in trials),
          'mean solver seconds per case',round(sum(float(r['solve_s']) for r in trials)/len(data),4))
    detail=[]; summary=[]
    for priority in ['tns','area','strict']:
        for step,allowed in STEPLIST.items():
            rows=[]
            for name,vals in data.items():
                assert set(DIRECT)<=set(vals)
                b=vals['base']
                y=choose(vals,priority,[m for m in allowed if m in vals])
                a,t=gains(b,y)
                assert feasible(b,y)
                if priority=='strict':assert y['worst_slack']>=b['worst_slack']
                rows.append(dict(case=name,kind=y['kind'],priority=priority,stage=step,
                    chosen=y['mode'],area=y['area'],tns=y['tns'],worst_slack=y['worst_slack'],
                    area_pct=a,tns_pct=t,slack_worse=int(y['worst_slack']<b['worst_slack'])))
            detail.extend(rows)
            eligible=[r['tns_pct'] for r in rows if r['tns_pct'] is not None]
            count=Counter(r['chosen'] for r in rows)
            ratio=lambda f:100*(1-sum(r[f] for r in rows)/sum(d['base'][f] for d in data.values()))
            m=dict(split=split,priority=priority,stage=step,n=len(rows),n_tns=len(eligible),
                   area_pct=round(statistics.mean(r['area_pct'] for r in rows),6),
                   tns_pct=round(statistics.mean(eligible),6) if eligible else None,
                   sum_area_pct=round(ratio('area'),6),sum_tns_pct=round(ratio('tns'),6) if eligible else None,
                   both_pass=len(rows),worst_slack_worse=sum(r['slack_worse'] for r in rows),
                   **{key:count[key] for key in FULL})
            summary.append(m)
            if priority!='strict' or step=='with_mip':
                print(priority,step,m['area_pct'],m['tns_pct'],'fallback',m['base'],'mix',m['mix_area']+m['mix_tns'],'slack worse',m['worst_slack_worse'])
    by_kind=[]
    for row in summary:
        pr,st=row['priority'],row['stage']
        for k in sorted({v['base']['kind'] for v in data.values()}):
            rs=[r for r in detail if (r['priority'],r['stage'],r['kind'])==(pr,st,k)]
            ts=[r['tns_pct'] for r in rs if r['tns_pct'] is not None]
            by_kind.append(dict(priority=pr,stage=st,kind=k,n=len(rs),
                            area_pct=round(statistics.mean(r['area_pct'] for r in rs),6),
                            tns_pct=round(statistics.mean(ts),6) if ts else None))
    save(RESULTS/(split+'_by_kind.csv'),by_kind)
    save(RESULTS/(split+'_decisions.csv'),detail)
    save(RESULTS/(split+'_summary.csv'),summary)
    rng=random.Random(190512)
    intervals=[]
    for mode in ['tns','area']:
        groups=defaultdict(list)
        for name,vals in data.items():
            changes=[]
            for menu in [OLD,DIRECT,FULL]:
                r=choose(vals,mode,[m for m in menu if m in vals])
                changes.append(gains(vals['base'],r)[mode=='tns'])
            if None in changes:continue
            a,b,c=changes
            assert c+1e-8>=b and b+1e-8>=a
            groups[vals['base']['kind']].append((c,c-a,c-b))
        boots=[]
        for _ in range(5000):
            draw=[v for vs in groups.values() for v in rng.choices(vs,k=len(vs))]
            boots.append(tuple(sum(col)/len(col) for col in zip(*draw)))
        for lab,col,orig in zip(['absolute','vs_original','vs_both'],zip(*boots),zip(*(row for g in groups.values() for row in g))):
            q=statistics.quantiles(col,n=40,method='inclusive')
            intervals.append(dict(priority=mode,metric=lab,value=round(statistics.mean(orig),6),
                lower=round(q[0],6),upper=round(q[-1],6)))
    save(RESULTS/(split+'_sensitivity.csv'),intervals)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--from-csv',action='store_true')
    ap.add_argument('--split',choices=['both','pilot','holdout'],default='both')
    args=ap.parse_args()
    assert not set(names('pilot')) & set(names('holdout'))
    assert len(set(names('pilot')))==100 and len(set(names('holdout')))==50
    for s in ['pilot','holdout'] if args.split=='both' else [args.split]:
        if not args.from_csv:collect(s)
        analyze(s)
if __name__=='__main__':main()
