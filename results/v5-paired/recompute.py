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
def pareto(opts,timed):
    def metrics(r):
        return [r['area'],-r['tns'],-r['worst_slack']] if timed else [r['area']]
    def worse(x,y):
        a=metrics(x);b=metrics(y)
        return a!=b and all(i>=j for i,j in zip(a,b))
    front=[x for x in opts if not any(worse(x,y) for y in opts)]
    def score(x):
        if not timed:return x['area']
        return ((.001-x['tns'])*x['area']**.25,-x['worst_slack'],x['area'])
    return min(front,key=score),[r['mode'] for r in front]
def signature(r):return [r.get(k) for k in ('net','rtl','area','tns','worst_slack')]
def check_pair(rec,job,groups,inputs,hist):
    n=rec['case'];sc=rec['scenario'];idx=job['scenes'].index(sc)
    assert rec['kind']==job['kind'] and rec['order'][0]==job['first'][idx]
    assert sorted(rec['order'])==['new','old']
    assert rec['rtl']==inputs[f'cases/case/{n}/tc.v']
    assert rec['sdc']==(inputs[f'cases/case/{n}/tc.sdc'] if sc=='sdc' else None)
    a,b=rec['old'],rec['new']
    assert a['chosen']=='base' and list(a['measurements'])==['base']
    assert list(b['measurements'])==['arrival','guard','native','flex']
    assert a['vectors']==b['vectors'] and a['vectors']>0
    assert a['cpus']==b['cpus']==groups[rec['group']]
    assert {cpu//128 for cpu in a['cpus']}=={rec['socket']}
    ref=a['measurements']['base']
    assert a['archived_base']==False and b['policy']=='v5_pareto' and not b.get('archived_base',False)
    assert 'area_pct' not in b and 'tns_pct' not in b
    previous_mode,old_sig,new_sigs=hist
    base_matches=signature(ref)==old_sig
    matched=sum(signature(w)==new_sigs[m] for m,w in b['measurements'].items())
    same_choice=previous_mode==b['chosen'] and signature(b['measurements'][b['chosen']])==new_sigs[previous_mode]
    timed=sc=='sdc'
    opts=list(b['measurements'].values())
    chosen,front=pareto(opts,timed)
    assert b['chosen']==chosen['mode'] and front==b['frontier']
    for arm in a,b:
        assert arm['case']==n and arm['scenario']==sc and arm['simulation']=='PASS'
        assert arm['net_sha256']==arm['measurements'][arm['chosen']]['net']
        assert 0<arm['selection_s']<=arm['with_simulation_s']<=arm['wall_s']
        for m,row in arm['measurements'].items():
            assert m==row['mode'] and row['cells']>0 and row['area']>0
            if m in ('native','guard'):assert row['sharing'] is not None
            assert ('sta.tcl' in row['steps'])==('tns' in row)==('worst_slack' in row)==(sc=='sdc')
            assert all(row['steps'][k]==v for k,v in ref['steps'].items() if k!='run.ys')
    first,second=[rec[x] for x in rec['order']]
    assert second['start_utc']>=first['start_utc']+first['wall_s']-0.001
    winner=b['measurements'][b['chosen']]
    area_pct=100*(1-winner['area']/ref['area'])
    tns_pct=tns_score=None
    worse=winner['area']>ref['area']
    if sc=='sdc':
        assert ref['tns']<0 and winner['tns']<=0
        tns_pct=100*(1-abs(winner['tns'])/abs(ref['tns']))
        # FAQ 2 uses signed TNS and ten times the period. Every bundled SDC uses 1 ns.
        tns_score=float((10-Decimal(str(ref['tns'])))/(10-Decimal(str(winner['tns'])))*100)
        worse=worse or winner['tns']<ref['tns']
    wns_worse=int(winner['worst_slack']<ref['worst_slack']) if timed else None
    wns_drop=ref['worst_slack']-winner['worst_slack'] if timed else None
    safe=[x['mode'] for x in opts if x['area']<=ref['area'] and (not timed or (
        x['tns']>=ref['tns'] and x['worst_slack']>=ref['worst_slack']))]
    improved=winner['area']<ref['area'] and (not timed or winner['tns']>ref['tns'])
    return dict(case=n,scenario=sc,kind=job['kind'],first=rec['order'][0],chosen=b['chosen'],
        area_old=ref['area'],area_new=winner['area'],area_gain_pct=area_pct,area_score=100+area_pct,
        period_ns=1 if sc=='sdc' else None,tns_old_ns=ref.get('tns'),tns_new_ns=winner.get('tns'),
        abs_tns_gain_pct=tns_pct,tns_score=tns_score,slack_old_ns=ref.get('worst_slack'),
        slack_new_ns=winner.get('worst_slack'),regression=int(worse),strict_improvement=int(improved),
        wns_worse=wns_worse,wns_drop_ns=wns_drop,safe_modes=','.join(safe),no_safe_choice=int(not safe),
        area_worse=int(winner['area']>ref['area']),tns_worse=int(winner['tns']<ref['tns']) if timed else None,
        cells_old=ref['cells'],cells_new=winner['cells'],
        old_wall_s=a['wall_s'],new_wall_s=b['wall_s'],delta_wall_s=b['wall_s']-a['wall_s'],
        old_precheck_s=a['selection_s'],new_precheck_s=b['selection_s'],old_start_utc=a['start_utc'],new_start_utc=b['start_utc'],
        vectors=a['vectors'],old_sim=a['simulation'],new_sim=b['simulation'],baseline_match=int(base_matches),matched_v5_routes=matched,v5_match=int(same_choice),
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
        strictly_improved=sum(r['strict_improvement'] for r in rs),area_worse=sum(r['area_worse'] for r in rs),
        tns_worse=sum(r['tns_worse'] for r in rs) if sc=='sdc' else None,
        wns_worse=sum(r['wns_worse'] for r in rs) if sc=='sdc' else None,
        no_safe_choice=sum(r['no_safe_choice'] for r in rs),same_v5=sum(r['v5_match'] for r in rs),
        **{m:sum(r['chosen']==m for r in rs) for m in ['arrival','guard','native','flex']},
        negative_slack=sum(r['slack_new_ns']<0 for r in rs) if sc=='sdc' else None,
        **timed('old'),**timed('new'),mean_delta_s=mean('delta_wall_s'),
        wall_pct_change=100*(mean('new_wall_s')/mean('old_wall_s')-1),
        faster=sum(r['new_wall_s']<r['old_wall_s'] for r in rs),vectors=sum(r['vectors'] for r in rs))
def main():
    if not __debug__:raise RuntimeError('Enable Python assertions')
    meta=read('run.json');groups=meta['groups']
    inputs=manifest('inputs.sha256')
    assert len(inputs)==10001 and meta['entry']['cases/lib/gscl45nm.lib']==inputs['cases/lib/gscl45nm.lib']
    assert meta['fixed'] and meta['parallel']==24 and meta['counts']=={'ok':5000} and meta['code_unchanged']
    assert meta['plan_sha256']==sha(D/'plan.json') and manifest('pairs.sha256')['pairs.jsonl.gz']==sha(D/'pairs.jsonl.gz')
    for n,h in manifest('manifest.sha256').items():
        if n.startswith('build/paired24c/'):assert sha(D/Path(n).name)==h
        else:assert meta['entry'][n]==h
    plan={j['case']:j for j in read('plan.json')}
    assert set(plan)=={f'case_{i:04d}' for i in range(1,5001)}
    cpus={i for g in groups for i in g}
    assert len(cpus)==96 and all(len(g)==4 and len({i//128 for i in g})==1 for g in groups)
    assert Counter(c//128 for c in cpus)=={0:48,1:48}
    sibs={i for siblings in meta['siblings'].values() for i in siblings}
    policies=cpus|sibs
    assert len(sibs)==96 and len(policies)==192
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
    quads=read('quads.json')
    topo=quads['topology']
    assert quads['groups']==groups and len(groups)==24 and len(topo)==512
    assert {x['cpu'] for x in topo}==set(range(512))
    assert Counter(x['siblings'] for x in topo)==Counter({f'{c},{c+256}':2 for c in range(256)})
    assert Counter(x['socket'] for x in topo)=={0:256,1:256}
    assert len({(x['socket'],x['core']) for x in topo})==256
    assert Counter(Counter(x['l3'] for x in topo).values())=={16:32}
    assert all(topo[c]['busy_pct']<5 and not topo[c]['other_affinity'] for c in policies)
    assert all(meta['siblings'][str(c)]==[c+256] and topo[c]['l3']==topo[c+256]['l3'] for c in cpus)
    assert all(len({topo[c]['l3'] for c in g})==1 for g in groups)
    assert meta['l3']==[[topo[g[0]]['l3']] for g in groups]
    assert len(set(topo[g[0]]['l3'] for g in groups))==24
    marks=[json.loads(x) for x in (D/'reservations.jsonl').read_text().splitlines()]
    assert marks[0]['event']=='hold' and marks[0]['single_l3']==24
    assert marks[-1]['event']=='released' and marks[-1]['holders']==24 and marks[-1]['locks']==192
    assert marks[-2]['event']=='finished' and marks[-2]['code']==0
    assert marks[0]['utc']<=meta['start']<meta['end']<=marks[-1]['utc']
    assert not any(e['event']=='conflict' for e in marks)
    checks=[e for e in marks if e['event']=='check']
    assert [e['n'] for e in checks]==list(range(1,len(checks)+1))
    assert all(not (set(x[a])&set(y[a])) for x,y in zip(checks,checks[1:]) for a in ('pinned','busy'))
    assert any(e['event']=='sampler_authenticated' for e in marks)
    assert all(e['own_sampler']==2 for e in checks if meta['start']<=e['utc']<meta['end'])
    hot=[e for e in checks if e['busy'] or e['pinned']]
    assert sha(D/'previous.jsonl.gz')=='c06d235731efe8b5fba011138183b0a73201b5606791bfee7823c07d2960286c'
    with gzip.open(D/'previous.jsonl.gz','rt') as f:
        hist={(n,sc):[ch,a,b] for n,sc,ch,a,b in map(json.loads,f)}
    assert len(hist)==10000
    assert (D/'harvest.log').read_text().strip()=='VERIFIED 10000 pairs 20000 output netlists '+sha(D/'pairs.jsonl.gz')
    stages=defaultdict(list)
    rows=[];maps=[]; slots=defaultdict(list);timeline=[];seen=set()
    with gzip.open(D/'pairs.jsonl.gz','rt') as f:
        for line in f:
            r=json.loads(line)
            key=(r['case'],r['scenario'])
            assert key not in seen
            seen.add(key)
            rows.append(check_pair(r,plan[r['case']],groups,inputs,hist.pop(key)))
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
    assert not hist and len(slots)==24
    bycase=defaultdict(dict)
    for r in rows:bycase[r['case']][r['scenario']]=r
    for n,items in bycase.items():
        a,b=[items[k] for k in plan[n]['scenes']]
        assert a['group']==b['group'] and a['first']!=b['first']
        assert max(a[k+'_start_utc']+a[k+'_wall_s'] for k in ['new','old'])<=min(b[k+'_start_utc'] for k in ['new','old'])+.001
    for block in slots.values():
        block.sort()
        assert all(a[1]<=b[0]+.0005 for a,b in zip(block,block[1:]))
    active=peak=0
    for t,d in sorted(timeline):
        active+=d;peak=max(peak,active)
    assert active==0 and peak==24
    table=[]
    for sc in ['sdc','free']:
        for kind in ['all','addsub','mul','muladd','addmul']:
            sub=[r for r in rows if r['scenario']==sc and kind in ['all',r['kind']]]
            assert Counter(r['first'] for r in sub)=={'old':len(sub)//2,'new':len(sub)//2}
            for order in ['all','old','new']:
                table.append(summary([r for r in sub if order in ['all',r['first']]],sc,kind,order))
    sizes=[]
    targets={'case_'+s for s in ('1645','1756','1838','2365','2852','4067','4704')}
    for sc in ['sdc','free']:
        seq=sorted([x for x in rows if x['scenario']==sc],key=lambda x:(x['area_old'],x['case']))
        for i in range(4):
            part=seq[i*1250:(i+1)*1250]
            for x in part:x['area_quartile']=i+1
            sizes.append(dict(**summary(part,sc,'Q'+str(i+1),'all'),min_area=part[0]['area_old'],max_area=part[-1]['area_old']))
        for item in (True,False):
            part=[x for x in seq if (x['case'] in targets)==item]
            sizes.append(dict(**summary(part,sc,'prior7' if item else 'other4993','all'),
                min_area=part[0]['area_old'],max_area=part[-1]['area_old']))
    save('sizes.csv',sizes)
    save('prior7.csv',[r for r in rows if r['case'] in targets])
    regressions=[r for r in rows if r['regression'] or r['wns_worse']]
    if regressions:save('exceptions.csv',sorted(regressions,key=lambda x:-(x['wns_drop_ns'] or 0)))
    util=defaultdict(list)
    events_sel=defaultdict(list)
    def flag(start,end,c):
        physical=c%256
        assert physical in cpus
        events_sel[physical].append((start,end))
    for prev,cur in zip(checks,checks[1:]):
        for c in cur['busy']+cur['pinned']:flag(prev['utc'],cur['utc'],c)
    for q in read('observations.json'):
        assert meta['start']<=q['start_utc']<=q['end_utc']<=meta['end']
        flag(q['start_utc'],q['end_utc'],q['physical_cpu'])
    last_cpu={}
    sib_events=0
    with gzip.open(D/'cpu.csv.gz','rt') as f:
        for rec in csv.DictReader(f):
            c=int(rec['cpu'])
            assert c in cpus and meta['start']<=float(rec['utc'])<=meta['end']
            time_cpu=float(rec['utc'])
            if float(rec['sibling_busy_pct'])>=10:
                flag(last_cpu.get(c,meta['start']),time_cpu,c)
                sib_events+=1
            last_cpu[c]=time_cpu
            util[c].append((float(rec['busy_pct']),float(rec['sibling_busy_pct'])))
    assert set(util)==cpus and len(set(map(len,util.values())))==1
    cpu_load={c:stats.fmean(x for x,y in a) for c,a in util.items()}
    sibling_load={c:stats.fmean(y for x,y in a) for c,a in util.items()}
    percore=defaultdict(list)
    allfreq=[]
    with gzip.open(D/'turbostat.tsv.gz','rt') as f:
        for l in f:
            p=l.split()
            if len(p)!=4 or not p[0].isdigit():continue
            c,b,m=int(p[0]),float(p[1]),float(p[2])
            assert c in cpus
            allfreq.append((b,m))
            if b>=50:percore[c].append((b,m))
    assert set(percore)==cpus
    def freq(vals):
        return dict(samples=len(vals),busy_weighted_mhz=sum(b*m for b,m in vals)/sum(b for b,m in vals),
                min_mhz=min(m for b,m in vals),max_mhz=max(m for b,m in vals),
                within_1pct=sum(2970<=m<=3030 for b,m in vals),within_2pct=sum(2940<=m<=3060 for b,m in vals))
    which={c:i+1 for i,g in enumerate(groups) for c in g}
    cores=[dict(cpu=c,socket=c//128,group=which[c],core=topo[c]['core'],l3=topo[c]['l3'],sibling=c+256,
        mean_busy_pct=cpu_load[c],sibling_mean_pct=sibling_load[c],**freq(percore[c])) for c in sorted(cpus)]
    balance=[dict(group=i+1,socket=g[0]//128,cpus=','.join(map(str,g)),l3=topo[g[0]]['l3'],
        cases=len(slots[i])//4,seconds=meta['group_seconds'][i],invocation_s=sum(v-u for u,v in slots[i]),
        mean_busy_pct=stats.fmean(cpu_load[c] for c in g),mean_sibling_pct=stats.fmean(sibling_load[c] for c in g))
        for i,g in enumerate(groups)]
    assert sum(q['cases'] for q in balance)==5000
    save('balance.csv',balance)
    save('topology.csv',[dict(x,group=which.get(x['cpu']%256),role=('compute' if x['cpu'] in cpus else 'sibling') if x['cpu'] in policies else 'outside') for x in topo])
    def overlap(row):
        g=groups[row['group']-1]
        start=min(row[k+'_start_utc'] for k in ('old','new'))
        stop=max(row[k+'_start_utc']+row[k+'_wall_s'] for k in ('old','new'))
        return sum(start<=b and a<=stop for c in g for a,b in events_sel[c])
    for r in rows:r['transient_checks']=overlap(r)
    impacted=[r for r in rows if r['transient_checks']]
    if impacted:save('transient.csv',impacted)
    times=[sum(r['old_wall_s']+r['new_wall_s'] for r in rows if r['socket']==s) for s in (0,1)]
    result=dict(circuits=len(plan),pairs=len(rows),commands=2*len(rows),maps=len(maps),matched_baselines=sum(r['baseline_match'] for r in rows),
       simulations_passed=sum((r['old_sim']=='PASS')+(r['new_sim']=='PASS') for r in rows),peak_tasks=peak,
       matched_v5_outputs=sum(r['v5_match'] for r in rows),matched_v5_routes=sum(r['matched_v5_routes'] for r in rows),
       groups=len(groups),physical_cores_used=len(cpus),cache_domains=24,cpu=meta['cpu'],
       reservation_checks=len(checks),transient_samples=len(hot),sibling_samples_ge10=sib_events,manual_observations=len(read('observations.json')),transient_pairs=len(impacted),holder_cpu_ticks=checks[-1]['sleep_ticks'],
       sibling_mean_pct=stats.fmean(sibling_load.values()),mean_busy_pct=stats.fmean(cpu_load.values()),
       busy_by_socket=[stats.fmean(cpu_load[c] for c in cpus if c//128==s) for s in (0,1)],
       all_frequency=freq(allfreq),min_group_s=min(meta['group_seconds']),max_group_s=max(meta['group_seconds']),socket_pct=[100*t/sum(times) for t in times],elapsed_s=meta['end']-meta['start'],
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
    result['sensitivity']=[summary([r for r in rows if r['scenario']==sc and not r['transient_checks']],sc,'no_transient','all') for sc in ['sdc','free']]
    text=json.dumps(result,indent=2,ensure_ascii=False)
    (ROOT/'audit.json').write_text(text+'\n')
    print('Verified',len(rows),'pairs,',len(maps),'mappings, peak',peak,', restored',len(policies),'policies')
if __name__=='__main__':main()
