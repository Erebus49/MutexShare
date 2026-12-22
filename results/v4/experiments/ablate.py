"""Controlled ablations on duplicate V3 routes. Recompute from mapped designs, no reruns."""
import argparse,csv
from pathlib import Path
from collections import Counter
from statistics import fmean
from compare import readrows,records,gains,safe,save,digest

def load_trials(folder,mode):
    path=folder/mode
    if not path.is_dir():path=folder/'raw'/(mode+'.jsonl.gz')
    d={}
    for pair in records(path):
        assert [r['scenario'] for r in pair]==['sdc','free']
        assert pair[0]['case']==pair[1]['case'] and pair[0]['rtl']==pair[1]['rtl']
        for r in pair:
            key=(r['case'],r['scenario'])
            assert key not in d
            d[key]=r
    return d

def run(v3,folder,out):
    if not __debug__:raise RuntimeError('Verification requires assertions')
    assert digest(v3)=='801fa3b0970b3d6ba8513b2c09cf1a75d86231d266f4dee97aceae9bbcd9b2b6'
    ref=readrows(v3)
    trials={}
    for mode,count in [('wide',968),('early',757),('demand',628),('compact',332)]:
        d=load_trials(folder,mode)
        assert len(d)==2*count
        trials[mode]=d
        for key,r in d.items():
            p=ref[key];old=p['new'];m=old['measurements']
            assert m['pack_heap_tree_native']['net']==m['pack_heap_tree_partial']['net']
            assert r['source']==p['rtl'] and r['sdc']==p['sdc'] and r['vectors']==old['vectors']
            assert r['simulation']=='PASS' and r['abc']==m['base']['steps']['map.abc']
            assert r['mode']==('adaptive' if mode=='demand' else mode)
    with (out/'quality.csv').open(encoding='utf-8-sig') as f:
        actual={(r['case'],r['scenario']):r for r in csv.DictReader(f)}
    assert len(actual)==len(ref)==10000
    rows=[]
    for sc in ['sdc','free']:
        s=(sc=='sdc')
        short='wide' if s else 'early'
        direct={k:v for k,v in trials[short].items() if v['route']=='compact_guard'}
        assert len(direct)==(968 if s else 626)*2
        assert all(r['short']>0 for r in direct.values())
        for label in ('v3','demand_only','short_only','v4'):
            stats=Counter();ag=[];tg=[];score=[]
            for key in sorted(ref):
                if key[1]!=sc:continue
                pair=ref[key]
                orig=pair['new'];m=orig['measurements']
                w=m[orig['chosen']];b=m['base']
                d=trials['demand'].get(key)
                a=direct.get(key)
                assert not d or (d['route']=='demand' and d['saved']>0)
                if label=='v3':alt=None
                elif label=='demand_only':alt=d
                elif label=='short_only':alt=a
                elif s:alt=a or d
                elif a and d:
                    alt=trials['compact'][key]
                    assert alt['route']=='compact_demand' and alt['short']>0 and alt['saved']==d['saved']
                else:alt=a or d
                win=alt is not None and safe(alt,w,s) and (alt['area']<w['area'] or (s and alt['tns']>w['tns']))
                final=alt if win else w
                if label=='v4':
                    assert final['net']==actual[key]['v4_net']
                    assert int(alt is not None)==int(actual[key]['new_candidate'])
                ga,gt,fs=gains(final,b,s)
                ag.append(ga);tg.append(gt);score.append(fs)
                stats['candidates']+=int(alt is not None)
                stats['better']+=int(win)
                stats['multifanout']+=int(win and alt.get('multifanout',0)>0)
                stats['saved']+=alt.get('saved',0) if win else 0
            assert len(ag)==5000
            rows.append(dict(scene=sc,strategy=label,cases=len(ag),**stats,area_gain_pct=fmean(ag),
                             abs_tns_gain_pct=fmean(tg) if s else None,tns_score=fmean(score) if s else None))
    save(out/'ablation.csv',rows)
    print('PASS 5370 candidate maps, 8 ablation rows')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--v3',type=Path,required=True);p.add_argument('--data',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    x=p.parse_args()
    run(x.v3,x.data,x.out)
