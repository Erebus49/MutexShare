"""Post-selection diagnostics only. Neither control is eligible to win."""
import argparse
import re
import statistics
from concurrent.futures import ThreadPoolExecutor
from large_report import audit,read,save,ROOT,OUT,STORE,FIELDS,names,csvrows,gains,admissible

CONTROLS=('pack_heap','pack_heap_tree')


def collect(jobs):
    cells=(ROOT/'cases/lib/gscl45nm.lib').read_bytes()
    lib={k:float(x) for k,x in re.findall(rb'(?m)^cell \((\w+)\) \{\s+(?:cell_footprint\s*:[^;]+;\s+)?area : ([\d.]+);',cells)}
    with ThreadPoolExecutor(jobs) as pool:
        checked=list(pool.map(audit,[(n,m,lib) for n in names('top100') for m in CONTROLS]))
    for c in checked:
        r=read(STORE/c['case']/c['mode']/'metrics.json')
        c.update({k:r[k] for k in ('area','tns')})
    save(OUT/'control_audit.csv',checked)


def aggregate():
    checked=csvrows('bits_controls')
    assert len(checked)==100 and {r['case'] for r in checked}==set(names('top100'))
    assert all(r['simulation']=='PASS' for r in checked)
    main=csvrows('measurements')
    rows=csvrows('control_audit')
    assert len(rows)==200 and all(r['mode'] in CONTROLS for r in rows)
    data={}
    for r in rows+main:
        for k in FIELDS:r[k]=float(r[k])
        data[r['case'],r['mode']]=r
    for r in csvrows('decisions'):
        if r['policy']=='balanced':data[r['case'],'balanced']=data[r['case'],r['chosen']]
    out=[]
    for group in ('train','test','top100'):
        for mode in CONTROLS+('pack_heap_tree_guard','balanced'):
            pairs=[(data[n,'base'],data[n,mode]) for n in names(group)]
            a,t=zip(*(gains(b,r) for b,r in pairs))
            row=dict(group=group,mode=mode,n=len(pairs),area_pct=round(statistics.mean(a),6),
                     tns_pct=round(statistics.mean(t),6),failed_screen=sum(not admissible(b,r) for b,r in pairs))
            if group=='top100':print(row)
            out.append(row)
    save(OUT/'attribution.csv',out)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--from-csv',action='store_true')
    p.add_argument('-j',type=int,default=4)
    args=p.parse_args()
    if not args.from_csv:collect(args.j)
    aggregate()
