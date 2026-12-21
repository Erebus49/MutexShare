"""Recompute the full-run summary with only Python 3.10+ standard library."""
from pathlib import Path
from collections import Counter,defaultdict
from statistics import fmean,median
from math import ceil,isclose
import csv,json,gzip,sys
root=Path(__file__).resolve().parent
preview=sys.argv[1:]==['--preview']
out=(root.parents[1]/'build/scale/results-check') if preview else root
raw=out if preview else out/'raw'
def save(name,items):
    with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(items[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(items)
def check(condition):
    if not condition:raise ValueError("Unexpected evidence")
def pctl(a,level):
    return sorted(a)[ceil(len(a)*level/100)-1]
meta=json.loads((raw/'run.json').read_bytes())
events=[json.loads(row) for row in (raw/'limits.jsonl').read_text().splitlines()]
original,locked=events[:2]
check(original['event']=='original' and locked['event']=='locked' and locked['utc']<=meta['start'])
check(len(locked['readings'])==208 and all(int(r['scaling_min_freq'])==int(r['scaling_max_freq'])==3000000 for r in locked['readings'].values()))
groups=[tuple(g) for g in meta['groups']]
cores={i for g in groups for i in g}
check(len(cores)==104 and len(groups)==26 and sum(c<128 for c in cores)==52 and all(0<c<256 for c in cores))
check(set(int(i) for i in locked['readings'])==cores|{int(i) for i in meta['siblings'].values()})
check(all(v==[3000000,3000000] for v in meta['bounds_khz'].values()) and meta['fixed'])
if not preview:
    restored=events[-1]
    check(restored['event']=='restored' and restored['ok'] and original['readings']==restored['readings'])
    check(meta['parallel']==25 and meta['bounds_after_khz']==meta['bounds_khz'] and meta['counts']=={'ok':5000})
    # Cover the entire benchmark interval. Account for shutdown separately.
    ticks=[meta['start']]+[x['utc'] for x in events if x['event']=='checked' and meta['start']<=x['utc']<=meta['end']]+[meta['end']]
    check(restored['utc']>meta['end'] and max(b-a for a,b in zip(ticks,ticks[1:]))<20)
prior={}
prior_maps={}
with (out/'reference_decisions.csv').open(encoding='utf-8-sig') as f:
    for r in csv.DictReader(f):prior[r['case'],r['scenario']]=r
with (out/'reference_maps.csv').open(encoding='utf-8-sig') as f:
    for r in csv.DictReader(f):
        prior_maps[r['case'],r['scenario'],r['mode']]=r
records=[]; alternatives=[]; timeline=[]; bins=defaultdict(list); slots=defaultdict(list)
modes=['base','pack_heap_tree_guard','pack_heap_tree_native','pack_heap_tree_partial']
with gzip.open(raw/'records.jsonl.gz','rt') as f:
    for line in f:
        r=json.loads(line)
        m=r['measurements']
        n,sc=r['case'],r['scenario']
        check(r['simulation']=='PASS' and r['all_four_match'] and not r['archived_base'])
        check(list(m)==modes and sc in ['sdc','free'])
        ref=prior[n,sc]
        check(ref['chosen']==r['chosen'] and ref['kind']==r['kind'] and ref['simulation']=='PASS')
        check(int(ref['vectors'])==r['vectors'])
        for k,v in m.items():
            h=prior_maps[n,sc,k]
            check(v['net']==h['net'] and v['rtl']==h['rtl'] and int(h['cells'])==v['cells'])
            for key in ['area','tns','worst_slack']:
                if key in v:check(v[key]==float(h[key]))
                else:check(sc=='free' and key!='area' and h[key]=='')
            alternatives.append(dict(case=n,scenario=sc,mode=k,area=v['area'],tns=v.get('tns'),
                                  worst_slack=v.get('worst_slack'),cells=v['cells'],net=v['net'],rtl=v['rtl']))
        b=m['base']; w=m[r['chosen']]
        check(w['net']==ref['sha256']==r['net_sha256'] and 0<w['area']<=b['area'])
        area=100*(1-w['area']/b['area'])
        check(isclose(area,r['area_pct'],abs_tol=1e-9))
        tns=None
        if sc=='sdc':
            check(b['tns']<0 and b['tns']<=w['tns']<=0 and b['worst_slack']<=w['worst_slack'])
            tns=100*(1-abs(w['tns'])/abs(b['tns']))
            check(isclose(tns,r['tns_pct'],abs_tol=1e-9))
            def score(v):
                return 1-v['area']/b['area'],1-v['tns']/b['tns']
            def priority(v):
                a,t=score(v)
                return min(a,t),t,a
            check(w==max((v for v in m.values() if v['area']<=b['area'] and v['tns']>=b['tns'] and v['worst_slack']>=b['worst_slack']),key=priority))
        else:check(w==min(m.values(),key=lambda x:x['area']))
        t0,d=r['start_utc'],r['wall_s']
        check(0<r['selection_s']<=r['with_simulation_s']<=d and t0>=meta['start'])
        if not preview:check(t0+d<=meta['end']+.005)
        cpu=tuple(r['cpus']);slot=groups.index(cpu)
        check(len({i//128 for i in cpu})==1 and len(cpu)==4)
        slots[slot].append((t0,t0+d))
        timeline.extend([(t0,1),(t0+d,-1)])
        info=dict(case=n,scenario=sc,kind=r['kind'],chosen=r['chosen'],base_area=b['area'],area=w['area'],
                  area_pct=area,base_tns=b.get('tns'),tns=w.get('tns'),tns_pct=tns,base_slack=b.get('worst_slack'),
                  worst_slack=w.get('worst_slack'),selection_s=r['selection_s'],verified_s=r['with_simulation_s'],
                  wall_s=d,vectors=r['vectors'],simulation=r['simulation'],socket=cpu[0]//128,group=slot+1,
                  cpus=','.join(map(str,cpu)),start_utc=t0,net_sha256=w['net'],four_maps_match=True)
        records.append(info)
        for kind in ('all',r['kind']):bins[sc,kind].append(info)
cases={x['case'] for x in records}
check(len({(x['case'],x['scenario']) for x in records})==len(records)==2*len(cases))
if not preview:check(cases=={f'case_{i:04d}' for i in range(1,5001)})
active=peak=0
for _,inc in sorted(timeline):
    active+=inc;peak=max(active,peak)
check(active==0 and peak<=25)
if not preview:check(peak==25)
summary=[]
for sc in ('sdc','free'):
    for kind in ('all','addsub','mul','muladd','addmul'):
        block=bins[sc,kind]
        if not block:continue
        times=[v['wall_s'] for v in block]
        improved=sum(v['area_pct']>0 and (sc=='free' or v['tns_pct']>0) for v in block)
        kept=sum(v['chosen']=='base' for v in block)
        check(improved+kept==len(block))
        summary.append(dict(scenario=sc,kind=kind,n=len(block),area_mean_pct=fmean(v['area_pct'] for v in block),
                   tns_mean_pct=fmean(v['tns_pct'] for v in block) if sc=='sdc' else None,improved=improved,kept_original=kept,
                   worse=sum(v['area_pct']<0 or (sc=='sdc' and v['tns_pct']<0) for v in block),
                   negative_slack=sum(v['worst_slack']<0 for v in block) if sc=='sdc' else None,
                   select_mean_s=fmean(v['selection_s'] for v in block),wall_mean_s=fmean(times),
                   wall_median_s=median(times),wall_p95_s=pctl(times,95),wall_max_s=max(times),over5=sum(t>5 for t in times),
                   vectors=sum(v['vectors'] for v in block)))
freq=defaultdict(list)
with gzip.open(raw/'turbostat.tsv.gz','rt') as f:
    for line in f:
        fields=line.split()
        if len(fields)!=4 or not fields[0].isdigit():continue
        c,busy,mhz,_=map(float,fields)
        check(int(c) in cores)
        if busy>=50:freq[int(c)].append((busy,mhz))
def calc(pairs):
    b=sum(a for a,v in pairs)
    return sum(a*v for a,v in pairs)/b if b else None
def vals(a):
    return {k:fn(x[1] for x in a) if a else None for k,fn in [('min_mhz',min),('max_mhz',max)]}
util=defaultdict(list)
with gzip.open(raw/'cpu.csv.gz','rt') as f:
    for row in csv.DictReader(f):util[int(row['cpu'])].append((float(row['busy_pct']),float(row['sibling_busy_pct'])))
percore=[];pergroup=[]
for i,g in enumerate(groups):
    blocks=sorted(slots[i])
    check(all(x[1]<=y[0] for x,y in zip(blocks,blocks[1:])))
    for c in g:
        a=freq[c];u=util[c]
        if not preview:check(len(a)>0 and len(u)>0)
        percore.append(dict(socket=c//128,group=i+1,cpu=c,sibling=meta['siblings'][str(c)],samples=len(a),mhz=calc(a),
             **vals(a),busy_pct=fmean(x for x,y in u),sibling_pct=fmean(y for x,y in u)))
    pergroup.append(dict(socket=g[0]//128,group=i+1,cpus=','.join(map(str,g)),trials=len(blocks),
                     trial_seconds=sum(end-start for start,end in blocks),
                     assigned_seconds=meta['group_seconds'][i] if not preview else None,
                     avg_mhz=calc([x for c in g for x in freq[c]])))
a=[x for data in freq.values() for x in data]
balance=[sum(r['trial_seconds'] for r in pergroup if r['socket']==s) for s in (0,1)]
report=dict(cases=len(cases),scenarios=len(records),maps=len(alternatives),peak_concurrent=peak,
            samples_busy50=len(a),weighted_mhz=calc(a),**vals(a),within_1pct=sum(2970<=m<=3030 for b,m in a),
            within_2pct=sum(2940<=m<=3060 for b,m in a),socket_seconds=balance,
            socket_pct=[x/sum(balance)*100 for x in balance],raw_log_duration_s=(meta.get('end',meta['start'])-meta['start']),
            sampling_s=2,periodic_policy_checks=sum(x['event']=='checked' for x in events),restored=not preview,
            max_check_gap_s=max(b-a for a,b in zip(ticks,ticks[1:])) if not preview else None,
            restoration_delay_s=restored['utc']-meta['end'] if not preview else None,
            summary=[v for v in summary if v['kind']=='all'])
save('summary',summary)
save('decisions',records)
save('mapped',alternatives)
save('baseline',[r for r in alternatives if r['mode']=='base'])
save('cores',percore)
save('groups',pergroup)
(out/'audit.json').write_text(json.dumps(report,indent=2)+'\n')
print(len(cases),'circuits, peak',peak,'tasks, MHz',round(calc(a),3),'CPU %',*[round(x,2) for x in report['socket_pct']])
