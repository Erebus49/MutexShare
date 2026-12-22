"""Reproduce the paired comparison from measured outputs with Python 3.10+."""
from pathlib import Path
from collections import Counter,defaultdict
import csv,gzip,json,hashlib,math,statistics as stats
from decimal import Decimal
ROOT=Path(__file__).resolve().parent
D=ROOT/'raw'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(filename,rows):
    with (ROOT/filename).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
def pct(data,p):
    return sorted(data)[math.ceil(len(data)*p/100)-1]
def manifest(p):
    return {line.split('  ',1)[1]:line.split('  ',1)[0] for line in (D/p).read_text().splitlines()}
def same(a,b):return math.isclose(a,b,abs_tol=1e-8)
def read(p):return json.loads((D/p).read_bytes())
def check_pair(rec,job,groups,inputs):
    n=rec['case'];sc=rec['scenario'];idx=job['scenes'].index(sc)
    assert rec['kind']==job['kind'] and rec['order'][0]==job['first'][idx]
    assert sorted(rec['order'])==['new','old']
    assert rec['rtl']==inputs[f'cases/case/{n}/tc.v']
    assert rec['sdc']==(inputs[f'cases/case/{n}/tc.sdc'] if sc=='sdc' else None)
    a,b=rec['old'],rec['new']
    assert a['chosen']=='base' and list(a['measurements'])==['base']
    assert list(b['measurements'])==['base','pack_heap_tree_guard','pack_heap_tree_native','pack_heap_tree_partial']
    assert a['vectors']==b['vectors'] and a['vectors']>0
    assert a['cpus']==b['cpus']==groups[rec['group']]
    assert {cpu//128 for cpu in a['cpus']}=={rec['socket']}
    ref=a['measurements']['base']
    assert ref==b['measurements']['base']
    for arm in a,b:
        assert arm['case']==n and arm['scenario']==sc and arm['simulation']=='PASS'
        assert arm['archived_base'] is False
        assert arm['net_sha256']==arm['measurements'][arm['chosen']]['net']
        assert 0<arm['selection_s']<=arm['with_simulation_s']<=arm['wall_s']
        for m,row in arm['measurements'].items():
            assert m==row['mode'] and row['cells']>0 and row['area']>0
            assert (row['sharing'] is None)==(m=='base')
            assert ('sta.tcl' in row['steps'])==('tns' in row)==('worst_slack' in row)==(sc=='sdc')
            assert all(row['steps'][k]==v for k,v in ref['steps'].items() if k!='run.ys')
    first,second=[rec[x] for x in rec['order']]
    assert second['start_utc']>=first['start_utc']+first['wall_s']-0.001
    winner=b['measurements'][b['chosen']]
    area_pct=100*(1-winner['area']/ref['area'])
    assert same(b['area_pct'],area_pct)
    tns_pct=tns_score=None
    worse=winner['area']>ref['area']
    if sc=='sdc':
        assert ref['tns']<0 and winner['tns']<=0
        tns_pct=100*(1-abs(winner['tns'])/abs(ref['tns']))
        assert same(b['tns_pct'],tns_pct)
        # FAQ 2 uses signed TNS and ten times the period. Every bundled SDC uses 1 ns.
        tns_score=float((10-Decimal(str(ref['tns'])))/(10-Decimal(str(winner['tns'])))*100)
        worse=worse or winner['tns']<ref['tns']
        def good(z):return z['area']<=ref['area'] and z['tns']>=ref['tns'] and z['worst_slack']>=ref['worst_slack']
        def priority(z):
            area=100*(1-z['area']/ref['area'])
            timing=100*(1-z['tns']/ref['tns'])
            return min(area,timing),timing,area
        assert winner==max((z for z in b['measurements'].values() if good(z)),key=priority)
    else:
        assert winner==min(b['measurements'].values(),key=lambda z:z['area'])
    return dict(case=n,scenario=sc,kind=job['kind'],first=rec['order'][0],chosen=b['chosen'],
        area_old=ref['area'],area_new=winner['area'],area_gain_pct=area_pct,area_score=100+area_pct,
        period_ns=1 if sc=='sdc' else None,tns_old_ns=ref.get('tns'),tns_new_ns=winner.get('tns'),
        abs_tns_gain_pct=tns_pct,tns_score=tns_score,slack_old_ns=ref.get('worst_slack'),
        slack_new_ns=winner.get('worst_slack'),regression=int(worse),cells_old=ref['cells'],cells_new=winner['cells'],
        old_wall_s=a['wall_s'],new_wall_s=b['wall_s'],delta_wall_s=b['wall_s']-a['wall_s'],
        old_precheck_s=a['selection_s'],new_precheck_s=b['selection_s'],old_start_utc=a['start_utc'],new_start_utc=b['start_utc'],
        vectors=a['vectors'],old_sim=a['simulation'],new_sim=b['simulation'],baseline_match=1,
        socket=rec['socket'],group=rec['group']+1,cpus=','.join(map(str,a['cpus'])),
        net_old=ref['net'],net_new=winner['net'],cross_region_expressions=(winner['sharing'] or [0]*5)[3])
def summary(rs,sc,kind,order):
    def mean(k):return stats.fmean(r[k] for r in rs)
    def timed(k):
        v=[r[k+'_wall_s'] for r in rs]
        return {k+'_'+name:x for name,x in dict(mean_s=stats.fmean(v),median_s=stats.median(v),
                  p95_s=pct(v,95),max_s=max(v),over5=sum(z>5 for z in v),precheck_mean_s=mean(k+'_precheck_s')).items()}
    return dict(scenario=sc,kind=kind,first=order,n=len(rs),area_gain_pct=mean('area_gain_pct'),
        area_score=mean('area_score'),abs_tns_gain_pct=mean('abs_tns_gain_pct') if sc=='sdc' else None,
        tns_score=mean('tns_score') if sc=='sdc' else None,regressions=sum(r['regression'] for r in rs),
        base_kept=sum(r['chosen']=='base' for r in rs),
        negative_slack=sum(r['slack_new_ns']<0 for r in rs) if sc=='sdc' else None,
        **timed('old'),**timed('new'),mean_delta_s=mean('delta_wall_s'),
        wall_pct_change=100*(mean('new_wall_s')/mean('old_wall_s')-1),
        faster=sum(r['new_wall_s']<r['old_wall_s'] for r in rs),vectors=sum(r['vectors'] for r in rs))
def main():
    if not __debug__:raise RuntimeError('Enable Python assertions')
    meta=read('run.json');groups=meta['groups']
    inputs=manifest('inputs.sha256')
    assert len(inputs)==10001 and meta['entry']['cases/lib/gscl45nm.lib']==inputs['cases/lib/gscl45nm.lib']
    assert meta['fixed'] and meta['parallel']==25 and meta['counts']=={'ok':5000} and meta['code_unchanged']
    assert meta['plan_sha256']==sha(D/'plan.json') and manifest('pairs.sha256')['pairs.jsonl.gz']==sha(D/'pairs.jsonl.gz')
    for n,h in manifest('manifest.sha256').items():
        if n.startswith('build/paired/'):assert sha(D/Path(n).name)==h
        else:assert meta['entry'][n]==h
    plan={j['case']:j for j in read('plan.json')}
    assert set(plan)=={f'case_{i:04d}' for i in range(1,5001)}
    cpus={i for g in groups for i in g}
    assert len(cpus)==104 and all(len(g)==4 and len({i//128 for i in g})==1 for g in groups)
    assert Counter(c//128 for c in cpus)=={0:52,1:52}
    sibs={i for siblings in meta['siblings'].values() for i in siblings}
    policies=cpus|sibs
    assert len(sibs)==104 and len(policies)==208
    assert meta['bounds_khz']==meta['bounds_after_khz']=={str(k):[3000000,3000000] for k in policies}
    events=[json.loads(x) for x in (D/'limits.jsonl').read_text().splitlines()]
    orig,lock,end=events[0],events[1],events[-1]
    assert orig['event']=='original' and lock['event']=='locked' and end['event']=='restored'
    assert end['ok'] and orig['readings']==end['readings'] and set(map(int,lock['readings']))==policies
    assert all(r['scaling_min_freq']==r['scaling_max_freq']=='3000000' for r in lock['readings'].values())
    assert lock['utc']<=meta['start']<meta['end']<=end['utc']
    ticks=[meta['start']]+[v['utc'] for v in events if v['event']=='checked' and meta['start']<v['utc']<meta['end']]+[meta['end']]
    maxgap=max(b-a for a,b in zip(ticks,ticks[1:]))
    assert maxgap<21
    stages=defaultdict(list)
    rows=[];maps=[]; slots=defaultdict(list);timeline=[];seen=set()
    with gzip.open(D/'pairs.jsonl.gz','rt') as f:
        for line in f:
            r=json.loads(line)
            key=(r['case'],r['scenario'])
            assert key not in seen
            seen.add(key)
            rows.append(check_pair(r,plan[r['case']],groups,inputs))
            for app in ('old','new'):
                v=r[app];t=v['start_utc'];finish=t+v['wall_s']
                stages[r['scenario'],app].append((v['selection_s'],v['with_simulation_s']-v['selection_s'],v['wall_s']-v['with_simulation_s'],v['wall_s']))
                assert meta['start']<=t<finish<=meta['end']+0.01
                timeline.extend([(t,1),(finish,-1)])
                slots[r['group']].append((t,finish))
                for name,w in v['measurements'].items():
                    stats5=w['sharing'] or [None]*5
                    maps.append(dict(case=r['case'],scenario=r['scenario'],app=app,mode=name,selected=int(name==v['chosen']),
                         area=w['area'],tns_ns=w.get('tns'),slack_ns=w.get('worst_slack'),cells=w['cells'],
                         regions=stats5[0],rewritten=stats5[1],moved=stats5[2],cross=stats5[3],groups=stats5[4],
                         net_hash=w['net'],rtl_hash=w['rtl'],script_hash=w['steps']['run.ys'],abc_hash=w['steps']['map.abc']))
    assert seen=={(n,sc) for n in plan for sc in ['sdc','free']} and len(maps)==50000
    for block in slots.values():
        block.sort()
        assert all(a[1]<=b[0]+.0005 for a,b in zip(block,block[1:]))
    active=peak=0
    for t,d in sorted(timeline):
        active+=d;peak=max(peak,active)
    assert active==0 and peak==25
    table=[]
    for sc in ['sdc','free']:
        for kind in ['all','addsub','mul','muladd','addmul']:
            sub=[r for r in rows if r['scenario']==sc and kind in ['all',r['kind']]]
            assert Counter(r['first'] for r in sub)=={'old':len(sub)//2,'new':len(sub)//2}
            for order in ['all','old','new']:
                table.append(summary([r for r in sub if order in ['all',r['first']]],sc,kind,order))
    percore=defaultdict(list)
    with gzip.open(D/'turbostat.tsv.gz','rt') as f:
        for l in f:
            p=l.split()
            if len(p)!=4 or not p[0].isdigit():continue
            c,b,m=int(p[0]),float(p[1]),float(p[2])
            assert c in cpus
            if b>=50:percore[c].append((b,m))
    assert set(percore)==cpus
    def freq(vals):
        return dict(samples=len(vals),busy_weighted_mhz=sum(b*m for b,m in vals)/sum(b for b,m in vals),
                min_mhz=min(m for b,m in vals),max_mhz=max(m for b,m in vals),
                within_1pct=sum(2970<=m<=3030 for b,m in vals),within_2pct=sum(2940<=m<=3060 for b,m in vals))
    cores=[dict(cpu=c,socket=c//128,**freq(percore[c])) for c in sorted(cpus)]
    times=[sum(r['old_wall_s']+r['new_wall_s'] for r in rows if r['socket']==s) for s in (0,1)]
    result=dict(circuits=len(plan),pairs=len(rows),commands=2*len(rows),maps=len(maps),matched_baselines=sum(r['baseline_match'] for r in rows),
       simulations_passed=sum((r['old_sim']=='PASS')+(r['new_sim']=='PASS') for r in rows),peak_tasks=peak,
       groups=len(groups),cpu=meta['cpu'],socket_pct=[100*t/sum(times) for t in times],elapsed_s=meta['end']-meta['start'],
       checks=len(ticks)-2,max_check_gap_s=maxgap,restored_policies=len(policies),restore_delay_s=end['utc']-meta['end'],
       frequency=freq([v for s in percore.values() for v in s]),summary=[t for t in table if t['kind']==t['first']=='all'])
    pieces=[]
    for sc in ('sdc','free'):
        for app in ('old','new'):
            v=stages[sc,app]
            assert len(v)==5000
            pre,sim,other,wall=[stats.fmean(c) for c in zip(*v)]
            assert same(wall,pre+sim+other)
            pieces.append(dict(scenario=sc,program=app,n=len(v),mean_precheck_s=pre,mean_verification_s=sim,mean_other_s=other,mean_wall_s=wall))
    save('stages.csv',pieces)
    save('pairs.csv',rows);save('mapped.csv',maps);save('summary.csv',table);save('cores.csv',cores)
    text=json.dumps(result,indent=2,ensure_ascii=False)
    (ROOT/'audit.json').write_text(text+'\n')
    print(text)
if __name__=='__main__':main()
