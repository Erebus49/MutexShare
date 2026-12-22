"""Recompute the V5 quality audit using only recorded data, separately from synthesis."""
import argparse, csv, gzip, hashlib, json, tempfile
from pathlib import Path
from collections import Counter, defaultdict
from statistics import fmean

ROOT=Path(__file__).resolve().parents[1]
R=ROOT/'reports'
D=R/'raw'
NAMES=('arrival','guard','native','flex')
EXPECTED={(f'case_{n:04d}',s) for n in range(1,5001) for s in ('sdc','free')}
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def readcsv(path):
    with path.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def save(path,rows,header=None):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        out=csv.DictWriter(f,fieldnames=header or list(rows[0]),lineterminator='\n')
        out.writeheader()
        out.writerows(rows)
def raw(path):
    if path.is_dir():
        for p in sorted(path.glob('case_*.json')):
            yield json.loads(p.read_bytes())
    else:
        with gzip.open(path,'rt') as f:
            for line in f:yield json.loads(line)
def keyed(path,inner=None):
    result={}
    for row in raw(path):
        source=row[inner] if inner else row
        key=source['case'],source['scenario']
        assert key not in result
        result[key]=row
    return result
def compatible(r,b,s,strict=False):
    return r['area']<=b['area'] and (not s or
        (r['tns']>=b['tns'] and (not strict or r['worst_slack']>=b['worst_slack'])))
def delta(r,b,key):
    return 100*(1-r[key]/b[key]) if key in b and b[key] else None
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
def summary(label,rows):
    n=len(rows)
    timed=rows[0]['scene']=='sdc'
    def avg(k):return fmean(x[k] for x in rows) if rows[0][k] is not None else None
    def cnt(k):return sum(x[k] for x in rows) if rows[0][k] is not None else None
    return dict(scene=rows[0]['scene'],group=label,n=n,
        v4_area_pct=avg('v4_area_pct'),v5_area_pct=avg('v5_area_pct'),
        v4_tns_pct=avg('v4_tns_pct'),v5_tns_pct=avg('v5_tns_pct'),
        v4_tns_score=avg('v4_tns_score'),v5_tns_score=avg('v5_tns_score'),
        area_worse=cnt('area_worse'),tns_worse=cnt('tns_worse'),any_worse=cnt('any_worse'),
        no_safe_route=cnt('no_safe_route'),worst_slack_worse=cnt('worst_slack_worse'),
        equal=cnt('equal'),both_better=cnt('both_better'),tns_below_zero=cnt('tns_below_zero'),
        v5_beats_v4=cnt('v5_beats_v4'),v4_beats_v5=cnt('v4_beats_v5'),tradeoff=cnt('tradeoff'),
        same=cnt('same'),v4_base_count=cnt('v4_base_count'),v4_no_safe_route=cnt('v4_no_safe_route'),
        first_unique=cnt('first_unique'),unavoidable_without_first=n-cnt('safe_without_first'),
        distinct_nets=avg('distinct_nets'),**{k:sum(r['mode']==k for r in rows) for k in NAMES})

def audit(out,partial=False):
    out.mkdir(exist_ok=True,parents=True)
    for name,digest in [('pairs','801fa3b0970b3d6ba8513b2c09cf1a75d86231d266f4dee97aceae9bbcd9b2b6'),
                        ('fresh','8f2225ab7552c7571de1e5a63b01148c17f31be14a2f4241a947d3fea17546f8')]:
        assert sha(D/(name+'.jsonl.gz'))==digest
    pairs=keyed(D/'pairs.jsonl.gz')
    previous=keyed(D/'fresh.jsonl.gz')
    assert set(pairs)==set(previous)==EXPECTED
    reference={(r['电路'],r['场景']) for r in readcsv(D/'v4-fallback.csv') if int(r['仅按面积和适用的TNS仍需回退'])}
    subjects={n for n,s in reference}
    assert len(subjects)==98 and len(reference)==126
    groups=json.loads((D/'full-cores.json').read_bytes())['groups']
    assert len(set(cpu for g in groups for cpu in g))==4*len(groups)
    raw5=keyed(R/'full' if partial else D/'v5.jsonl.gz')
    assert set(raw5)<=EXPECTED
    if not partial:assert set(raw5)==EXPECTED
    pairs98=keyed(D/'paired98.jsonl.gz','new') if not partial else {}
    if not partial:assert set(pairs98)=={k for k in EXPECTED if k[0] in subjects}
    checks=Counter()
    bycpu=Counter()
    orders=Counter()
    rows=[]; alternatives=[]; strategies=defaultdict(list)
    scripts=defaultdict(set)
    for key in sorted(raw5):
        n,scene=key;s=scene=='sdc'
        p=pairs[key];base=p['old']['measurements']['base']
        v4=previous[key];v=raw5[key]
        old=v4['measurements'][v4['chosen']]
        assert p['old']['chosen']=='base' and base['net']==p['old']['net_sha256']
        assert p['rtl']==v['source']==v4['source'] and p['sdc']==v['sdc']==v4['sdc']
        assert p['old']['simulation']==v4['simulation']==v['simulation']=='PASS'
        assert p['old']['vectors']==v4['vectors']==v['vectors'] and not p['old']['archived_base']
        assert v4['net_sha256']==old['net'] and compatible(old,base,s,True)
        for k in ('area','tns','worst_slack','net','rtl'):
            assert v4['measurements']['base'].get(k)==base.get(k)
        v4_opts=[r for k,r in v4['measurements'].items() if k!='base']
        old_impossible=not any(compatible(r,base,s) for r in v4_opts)
        assert old_impossible==(key in reference)
        maps=v['measurements']
        assert v['policy']=='v5_pareto' and tuple(maps)==NAMES and v['cpus'] in groups
        assert v['cpus'][0]//128==v['cpus'][-1]//128
        bycpu[v['cpus'][0]//128]+=1
        opts=list(maps.values())
        for mode,r in maps.items():
            assert r['mode']==mode and r['area']>0 and r['abc']==base['steps']['map.abc']
            assert ('tns' in r)==s and ('worst_slack' in r)==s and (not s or r['tns']<=0)
            assert len(r['net'])==len(r['rtl'])==len(r['ys'])==64
            scripts[scene,mode].add(r['ys'])
            checks['maps']+=1
        assert (maps['arrival']['pins']>0)==s
        best,front=pareto(opts,s)
        assert front==v['frontier'] and best['mode']==v['chosen'] and best['net']==v['net_sha256']
        if key in pairs98:
            z=pairs98[key]
            assert set(z)=={'new','original'} and z['original']['cpus']==z['new']['cpus']
            assert not set(z['new']['cpus']).intersection(c for g in groups for c in g)
            orders[scene,next(iter(z))]+=1
            for label,meas in [('original',base),('new',best)]:
                row=z[label]
                assert row['case']==n and row['scenario']==scene and row['simulation']=='PASS'
                assert row['vectors']==v['vectors'] and row['chosen']==meas['mode']
                assert row['net_sha256']==meas['net'],(key,row['net_sha256'],meas['net'])
                for o,record in row['measurements'].items():
                    ref=base if label=='original' else maps[o]
                    assert all(ref[k]==value for k,value in record.items())
                checks['paired_commands']+=1
        checks['commands']+=1;checks['vectors']+=v['vectors']
        checks['arrival_pooled']+=int(maps['arrival']['pooled']>0)
        checks['arrival_held']+=int(maps['arrival']['held']>0)
        checks['arrival_permuted']+=int(maps['arrival']['aligned']>0)
        checks['arrival_soft']+=maps['arrival']['soft']
        checks['flex_tree']+=int(maps['flex']['route']=='tree')
        for omitted in ('none',*NAMES):
            pool=[r for r in opts if r['mode']!=omitted]
            chosen=pareto(pool,s)[0]
            strategies[scene,'drop_'+omitted].append((chosen,base,not any(compatible(x,base,s) for x in pool)))
        for k,r in maps.items():
            strategies[scene,'only_'+k].append((r,base,not compatible(r,base,s)))
        # Counterfactuals are reported separately from the measured V5 run.
        three=pareto(v4_opts,s)[0]
        strategies[scene,'V4_three_with_V5_selector'].append((three,base,old_impossible))
        strategies[scene,'V4_original_with_base'].append((old,base,False))
        if s:
            constrained=[r for r in opts if compatible(r,base,True,True)]
            checks['wns_or_area_tns_unavoidable']+=int(not constrained)
            for power in (.25,.5,1.):
                # Sensitivity only. No external reference enters the ranking.
                def cost(q):
                    return ((.001-q['tns'])*q['area']**.25*(.001+max(0,-q['worst_slack']))**power,
                            -q['worst_slack'],q['area'])
                tighter=min((q for q in opts if q['mode'] in front),key=cost)
                strategies[scene,'worst_weight_'+str(power)].append((tighter,base,not any(compatible(x,base,s) for x in opts)))
        ap=delta(best,base,'area');tp=delta(best,base,'tns')
        equal=lambda a,b: a['area']==b['area'] and (not s or a['tns']==b['tns'])
        same=equal(best,old)
        beat=compatible(best,old,s) and not same
        loses=compatible(old,best,s) and not same
        w=best.get('worst_slack')
        impossible=not any(compatible(r,base,s) for r in opts)
        row=dict(case=n,scene=scene,kind=p['kind'],mode=best['mode'],frontier='|'.join(front),
            flex=maps['flex']['route'],base_area=base['area'],v4_area=old['area'],v5_area=best['area'],
            v4_area_pct=delta(old,base,'area'),v5_area_pct=ap,
            base_tns=base.get('tns'),v4_tns=old.get('tns'),v5_tns=best.get('tns'),
            v4_tns_pct=delta(old,base,'tns'),v5_tns_pct=tp,
            v4_tns_score=100*(10-base['tns'])/(10-old['tns']) if s else None,
            v5_tns_score=100*(10-base['tns'])/(10-best['tns']) if s else None,
            base_worst_slack=base.get('worst_slack'),v4_worst_slack=old.get('worst_slack'),v5_worst_slack=w,
            chosen_without_first=pareto(opts[1:],s)[0]['mode'],
            safe_without_first=int(any(compatible(q,base,s) for q in opts[1:])),
            first_unique=int(all(opts[0]['net']!=q['net'] for q in opts[1:])),
            area_worse=int(ap<0),tns_worse=int(tp<0) if s else None,any_worse=int(not compatible(best,base,s)),
            worst_slack_worse=int(w<base['worst_slack']) if s else None,no_safe_route=int(impossible),
            equal=int(equal(best,base)),both_better=int(ap>0 and (not s or tp>0)),
            tns_below_zero=int(best['tns']<0) if s else None,
            v4_no_safe_route=int(old_impossible),v4_base_count=int(v4['chosen']=='base'),
            v5_beats_v4=int(beat),v4_beats_v5=int(loses),tradeoff=int(not (same or beat or loses)),same=int(same),
            distinct_nets=len({r['net'] for r in opts}),target98=int(n in subjects),
            vectors=v['vectors'],base_net=base['net'],v4_net=old['net'],v5_net=best['net'])
        rows.append(row)
        alt=dict(case=n,scene=scene,chosen=best['mode'],flex=maps['flex']['route'])
        for label,r in [('original',base),*maps.items()]:
            for k in ('area','tns','worst_slack'):alt[label+'_'+k]=r.get(k)
        alternatives.append(alt)
    assert all(len(x)==1 for x in scripts.values())
    summaries=[];sizes=[];ablation=[]
    for scene in ('sdc','free'):
        rs=[x for x in rows if x['scene']==scene]
        if not rs:continue
        for group in ('all','addsub','mul','muladd','addmul','target98','v4_no_safe_route','v4_base_count'):
            focus=[r for r in rs if group in ('all',r['kind']) or r.get(group)]
            if focus:summaries.append(summary(group,focus))
        ordered=sorted(rs,key=lambda r:(r['base_area'],r['case']))
        for i in range(4):
            sub=ordered[i*len(rs)//4:(i+1)*len(rs)//4]
            if sub:sizes.append(dict(**summary('Q'+str(i+1),sub),low=sub[0]['base_area'],high=sub[-1]['base_area']))
        for (sc,name),a in strategies.items():
            if sc!=scene:continue
            valid=a[0][0] is not None
            ablation.append(dict(scene=sc,strategy=name,n=len(a),
                area_pct=fmean(delta(r,b,'area') for r,b,_ in a) if valid else None,
                tns_pct=fmean(delta(r,b,'tns') for r,b,_ in a) if valid and sc=='sdc' else None,
                regressions=sum(not compatible(r,b,sc=='sdc') for r,b,_ in a) if valid else None,
                worst_slack_worse=sum(r['worst_slack']<b['worst_slack'] for r,b,_ in a) if sc=='sdc' else None,
                no_safe_route=sum(t for r,b,t in a)))
    save(out/'quality.csv',rows)
    save(out/'routes.csv',alternatives)
    save(out/'summary.csv',summaries)
    save(out/'quartiles.csv',sizes)
    save(out/'ablation.csv',ablation)
    save(out/'regressions.csv',[r for r in rows if r['any_worse'] or r['worst_slack_worse']],list(rows[0]))
    save(out/'targets.csv',[r for r in rows if r['target98']],list(rows[0]))
    if not partial:
        assert len(orders)==4 and set(orders.values())=={49}
        assert checks['paired_commands']==392 and checks['commands']==10000 and checks['maps']==40000
        assert checks['vectors']==5984128
        for path,count in [('short_formal.csv',308),('routes.csv',243)]:
            cases=readcsv(D/path)
            assert len(cases)==count and all(r['status']=='PASS' for r in cases)
            checks['SAT_checks']+=count
        public=readcsv(D/'public_cec.csv')
        assert len(public)==12
        assert all(r['rtl_cec']=='PASS' and r['gate_cec']==('TIMEOUT' if r['case']=='case_2255' else 'PASS') for r in public)
        for r in public:
            m=raw5[r['case'],r['scenario']]
            assert r['net_sha256']==m['net_sha256'] and m['chosen']==r['route']
            for k in ('rtl_cec','gate_cec'):checks[k+'_'+r[k]]+=1
        proof=json.loads((D/'proof2255.json').read_bytes())
        assert proof['case']=='case_2255'
        for sc in ['sdc','free']:
            v=raw5['case_2255',sc]
            assert v['net_sha256']==proof['net'][sc] and v['source']==proof['source']
        assert len(proof['checks'])==5 and all(t=='PASS' for t in proof['checks'].values())
        checks['case2255_extra_cec']=5
        rebuilt=keyed(D/'rebuilt.jsonl.gz')
        assert len(rebuilt)==26
        for k,copy in rebuilt.items():
            orig=raw5[k]
            for field in ('chosen','frontier','measurements','simulation','net_sha256','source','sdc','vectors'):
                assert copy[field]==orig[field],(k,field)
        checks['rebuilt_matched']=len(rebuilt)
        assert 'PASS 10000' in (D/'full.log').read_text()
    data=dict(checks=dict(checks),sockets=dict(bycpu),original_first={s:orders[s,'original'] for s in ('sdc','free')},
              groups=len(groups),script_hashes={sc+'/'+m:next(iter(v)) for (sc,m),v in sorted(scripts.items())})
    (out/'audit.json').write_text(json.dumps(data,indent=2,sort_keys=True)+'\n')
    print(dict(checks))
    for r in summaries:
        if r['group'] not in ('all','v4_no_safe_route','target98'):continue
        print(r['scene'],r['group'],r['n'],r['v5_area_pct'],r['v5_tns_pct'],r['any_worse'],r['worst_slack_worse'])
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    p=argparse.ArgumentParser()
    p.add_argument('--write',type=Path)
    p.add_argument('--partial',action='store_true')
    a=p.parse_args()
    if a.write:audit(a.write,a.partial)
    else:
        assert not a.partial
        with tempfile.TemporaryDirectory() as temp:
            dest=Path(temp)
            audit(dest)
            for fn in dest.iterdir():assert fn.read_bytes()==(R/'final'/fn.name).read_bytes(),fn.name
            print('PASS. All derived tables reproduced byte for byte.')
