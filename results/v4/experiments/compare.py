"""Independently verify measured outputs and publish paired quality tables; no synthesis."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean
import argparse, csv, gzip, hashlib, json, math
ROOT=Path(__file__).resolve().parents[1]
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def safe(a,b,constrained):
    return a['area']<=b['area'] and (not constrained or
           (a['tns']>=b['tns'] and a['worst_slack']>=b['worst_slack']))
def gains(r,b,s):
    a=100*(1-r['area']/b['area'])
    if not s:return a,None,None
    assert b['tns']<0
    return a,100*(1-abs(r['tns'])/abs(b['tns'])),100*(10-b['tns'])/(10-r['tns'])
def save(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        wr.writeheader();wr.writerows(rows)
def records(path):
    if not path.exists():raise FileNotFoundError(path)
    if path.is_file():
        with gzip.open(path,'rt') as f:
            for s in f:yield json.loads(s)
    else:
        for p in sorted(path.glob('*.json')):yield json.loads(p.read_bytes())
def readrows(path):
    result={}
    for r in records(path):
        key=(r['case'],r['scenario'])
        assert key not in result
        result[key]=r
    return result
def compare(args):
    if not __debug__:raise RuntimeError("Verification requires assertions")
    assert digest(args.v3)=='801fa3b0970b3d6ba8513b2c09cf1a75d86231d266f4dee97aceae9bbcd9b2b6'
    v3=readrows(args.v3)
    expected={(f'case_{i:04d}',sc) for i in range(1,5001) for sc in ['sdc','free']}
    assert set(v3)==expected
    fresh=readrows(args.fresh) if args.fresh else {}
    assert set(fresh)<=expected
    if args.full:assert set(fresh)==expected
    scans={}
    for sc,probe in (('sdc','wide'),('free','compact')):
        with (args.data/('scan-'+probe+'.csv')).open() as f:
            for r in csv.DictReader(f):
                scans[r['case'],sc]=r
    assert set(scans)==expected
    delta={}
    if args.delta:
        for mode in ('wide','early','demand','compact'):
            path=args.data/mode
            if not path.is_dir():path=args.data/'raw'/(mode+'.jsonl.gz')
            for pair in records(path):
                for r in pair:delta[r['case'],r['scenario'],mode]=r
    checked=Counter()
    out=[]
    for key in sorted(expected):
        prev=v3[key];n,sc=key;s=sc=='sdc'
        b=prev['old']['measurements']['base']
        old=prev['new']; oldmaps=old['measurements'];w=oldmaps[old['chosen']]
        native=oldmaps['pack_heap_tree_native'];partial=oldmaps['pack_heap_tree_partial']
        assert oldmaps['base']==b and old['case']==n and old['scenario']==sc
        assert prev['old']['case']==n and prev['old']['scenario']==sc
        assert old['simulation']==prev['old']['simulation']=='PASS'
        assert old['vectors']==prev['old']['vectors'] and not old['archived_base']
        assert prev['old']['chosen']=='base' and prev['old']['net_sha256']==b['net']
        assert w['net']==old['net_sha256']
        assert list(oldmaps)==['base','pack_heap_tree_guard','pack_heap_tree_native','pack_heap_tree_partial']
        def score(r):
            a,t,_=gains(r,b,s)
            return (min(a,t),t,a) if s else (a,)
        expected_old=max((r for r in oldmaps.values() if safe(r,b,s)),key=score)
        assert expected_old['mode']==w['mode']
        assert scans[key]['kind']==prev['kind']
        assert bool(int(scans[key]['duplicate']))==(native['rtl']==partial['rtl'])
        assert safe(w,b,s)
        scan=scans[key];changed=bool(int(scan['changed']))
        assert changed==(scan['route'] in ('compact_guard','compact_demand','demand'))
        if changed:
            assert scan['duplicate']=='1'
            for k in ['area','tns','worst_slack','net','rtl']:assert native.get(k)==partial.get(k)
        else:assert scan['rtl']==partial['rtl']
        if changed and args.delta:
            group={'compact_guard':'wide' if s else 'early','compact_demand':'compact','demand':'demand'}[scan['route']]
            alt=delta[n,sc,group]
            assert alt['source']==prev['rtl'] and alt['sdc']==prev['sdc']
            assert alt['simulation']=='PASS' and alt['vectors']==old['vectors']
            assert alt['abc']==b['steps']['map.abc'] and alt['rtl']==scan['rtl']
            assert alt['route']==scan['route'] and alt.get('saved',0)==int(scan['saved'])
        else:alt=partial
        if key in fresh:
            t=fresh[key];maps=t['measurements']
            assert t['net_sha256']==maps[t['chosen']]['net']
            assert t['policy']=='v4_nonregression' and t['scenario']==sc and t['case']==n
            assert maps['flex'].get('saved',0)==int(scan['saved'])
            assert maps['flex'].get('multifanout',0)==int(scan['multifanout'])
            assert t['simulation']=='PASS' and t['vectors']==old['vectors'] and not t['archived_base']
            assert t['source']==prev['rtl'] and t['sdc']==prev['sdc']
            assert len(set(t['cpus']))==4
            assert list(maps)==['base','pack_heap_tree_guard','pack_heap_tree_native','flex']
            for mode,r in maps.items():
                assert r['abc']==b['steps']['map.abc']
                if mode=='flex':
                    assert r['route']==scan['route'] and r['rtl']==scan['rtl']
                    if changed and not args.delta:alt=r
                reference=alt if mode=='flex' else oldmaps[mode]
                for attr in ('net','rtl','area','tns','worst_slack'):
                    assert r.get(attr)==reference.get(attr),(key,mode,attr,r.get(attr),reference.get(attr))
            assert maps[t['prior_mode']]['net']==w['net'],key
            assert maps[t['prior_mode']]['area']==w['area']
            assert maps[t['prior_mode']].get('tns')==w.get('tns')
            assert maps[t['prior_mode']].get('worst_slack')==w.get('worst_slack')
            checked['commands']+=1
            checked['maps']+=len(maps)
            checked['vectors']+=t['vectors']
        else:assert args.delta or not changed
        win=changed and safe(alt,w,s) and (alt['area']<w['area'] or (s and alt['tns']>w['tns']))
        final=alt if win else w
        assert safe(final,w,s) and safe(final,b,s)
        if key in fresh:
            assert t['changed_vs_v3']==win
            assert maps[t['chosen']]['net']==final['net']
        ga,gt,ft=gains(w,b,s)
        na,nt,nf=gains(final,b,s)
        if key in fresh:
            assert math.isclose(na,t['area_pct'],abs_tol=1e-10)
            if s:
                assert math.isclose(nt,t['tns_pct'],abs_tol=1e-10)
                assert math.isclose(final['worst_slack']-b['worst_slack'],t['worst_change_ns'],abs_tol=1e-10)
        out.append(dict(case=n,scenario=sc,kind=prev['kind'],v4_fresh=int(key in fresh),new_candidate=int(changed),
            route=scan['route'],v3_mode=w['mode'],v4_mode=scan['route'] if win else w['mode'],improved=int(win),
            changed_multifanout=int(win and int(scan['multifanout'])>0),saved_multipliers_if_chosen=int(scan['saved']) if win else 0,
            base_area=b['area'],v3_area=w['area'],v4_area=final['area'],v3_area_gain_pct=ga,v4_area_gain_pct=na,
            base_tns_ns=b.get('tns'),v3_tns_ns=w.get('tns'),v4_tns_ns=final.get('tns'),
            v3_abs_tns_gain_pct=gt,v4_abs_tns_gain_pct=nt,v3_tns_score=ft,v4_tns_score=nf,
            v3_worst_slack_ns=w.get('worst_slack'),v4_worst_slack_ns=final.get('worst_slack'),
            base_worst_slack_ns=b.get('worst_slack'),
            vs_v3_area_gain_pct=100*(1-final['area']/w['area']),
            vs_v3_abs_tns_gain_pct=100*(1-abs(final['tns']/w['tns'])) if s and w['tns'] else None,
            base_net=b['net'],v3_net=w['net'],v4_net=final['net'],vectors=old['vectors']))
    summaries=[]
    for sc in ['sdc','free']:
        for k in ('all','addsub','mul','muladd','addmul'):
            rs=[r for r in out if r['scenario']==sc and k in ('all',r['kind'])]
            def mean(metric):return fmean(r[metric] for r in rs) if rs[0][metric] is not None else None
            stats=dict(scene=sc,kind=k,n=len(rs),fresh=sum(r['v4_fresh'] for r in rs),
                new_candidate=sum(r['new_candidate'] for r in rs),better=sum(r['improved'] for r in rs),
                better_area=sum(r['v4_area']<r['v3_area'] for r in rs),
                better_tns=sum(r['v4_tns_ns']>r['v3_tns_ns'] for r in rs) if sc=='sdc' else None,
                both_better=sum(r['v4_area']<r['v3_area'] and r['v4_tns_ns']>r['v3_tns_ns'] for r in rs) if sc=='sdc' else None,
                worse=sum((r['v4_area']>r['v3_area'] or (sc=='sdc' and (
                  r['v4_tns_ns']<r['v3_tns_ns'] or r['v4_worst_slack_ns']<r['v3_worst_slack_ns']))) for r in rs),
                was_base=sum(r['v3_mode']=='base' for r in rs),now_base=sum(r['v4_mode']=='base' for r in rs),
                multi=sum(r['changed_multifanout'] for r in rs),
                saved=sum(r['saved_multipliers_if_chosen'] for r in rs))
            for m in ('v3_area_gain_pct','v4_area_gain_pct','v3_abs_tns_gain_pct','v4_abs_tns_gain_pct','v3_tns_score','v4_tns_score'):
                stats[m]=mean(m)
            stats['vs_v3_area_gain_pct']=mean('vs_v3_area_gain_pct')
            stats['vs_v3_abs_tns_gain_pct']=mean('vs_v3_abs_tns_gain_pct')
            stats['v4_timing_violations']=sum(r['v4_tns_ns']<0 for r in rs) if sc=='sdc' else None
            stats['v4_better_than_base']=sum(r['v4_area']<r['base_area'] and (
                sc!='sdc' or r['v4_tns_ns']>r['base_tns_ns']) for r in rs)
            summaries.append(stats)
    args.out.mkdir(parents=True,exist_ok=True)
    save(args.out/'quality.csv',out)
    save(args.out/'summary.csv',summaries)
    tiers=[]
    for sc in ['sdc','free']:
        ranked=sorted((x for x in out if x['scenario']==sc),key=lambda x:(x['base_area'],x['case']))
        assert len(ranked)==5000
        for i in range(4):
            seg=ranked[i*1250:(i+1)*1250]
            tiers.append(dict(scene=sc,area_quartile=i+1,n=len(seg),min_base_area=seg[0]['base_area'],
               max_base_area=seg[-1]['base_area'],new_candidate=sum(x['new_candidate'] for x in seg),
               improved=sum(x['improved'] for x in seg),
               vs_v3_area_gain_pct=fmean(x['vs_v3_area_gain_pct'] for x in seg),
               vs_v3_abs_tns_gain_pct=fmean(x['vs_v3_abs_tns_gain_pct'] for x in seg) if sc=='sdc' else None))
    save(args.out/'quartiles.csv',tiers)
    wins={sc:{r['case'] for r in out if r['scenario']==sc and r['improved']} for sc in ['sdc','free']}
    detail=dict(checked=checked,both_scenarios_improved=len(wins['sdc']&wins['free']),unique_improved_designs=len({r['case'] for r in out if r['improved']}),
                routes={s:dict(Counter(r['v4_mode'] for r in out if r['scenario']==s and r['improved'])) for s in ('sdc','free')},results=summaries)
    (args.out/'audit.json').write_text(json.dumps(detail,ensure_ascii=False,indent=2)+'\n')
    print(checked,detail['routes'])
    for row in summaries:
        if row['kind'] in ('all','muladd'):print(row)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--v3',type=Path,default=ROOT.parent/'reports/paired232/raw/pairs.jsonl.gz')
    p.add_argument('--data',type=Path,default=ROOT/'reports')
    p.add_argument('--delta',action='store_true')
    p.add_argument('--fresh',type=Path)
    p.add_argument('--full',action='store_true')
    p.add_argument('--out',type=Path,required=True)
    compare(p.parse_args())
