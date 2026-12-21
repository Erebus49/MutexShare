"""One fresh end-to-end run. Save all input bindings and the remeasured winner."""
from pathlib import Path
import os,sys,shutil,time,json,re,argparse,concurrent.futures as fut

def main():
    start=time.monotonic()
    ap=argparse.ArgumentParser()
    ap.add_argument('case')
    ap.add_argument('output',type=Path)
    ap.add_argument('--priority',choices=['area','tns','strict'],default='tns')
    ap.add_argument('-j',type=int,default=4)
    ap.add_argument('--budget',type=float,default=.4)
    ap.add_argument('--formal',action='store_true',help='Prove the exported winner with SAT and use ABC CEC on proof timeout')
    args=ap.parse_args()
    name='case_'+args.case.removeprefix('case_').zfill(4)
    if not re.fullmatch(r'case_\d{4}',name) or not (1<=int(name[5:])<=5000):ap.error('Expected a public case number')
    if args.j<1 or args.budget<=0:ap.error('Workers and MIP time must be positive')
    out=args.output.resolve()
    if out.exists():ap.error('Please use a new output directory')
    os.environ['MS_EVAL_DIR']=str(out/'work')
    from bind import ALL, one, read
    from v2_flow import ROOT,STORE,map_one,CASES
    from analyze import save,choose,gains
    sys.path.insert(0,str(ROOT/'tests'))
    from v2_outputs import cell_library,simulate
    from cec import prove_auto
    out.mkdir(parents=True)
    with fut.ThreadPoolExecutor(args.j) as pool:
        # Start the dependent characterization pass first.
        runs={m:pool.submit(map_one,name,m) for m in ['timed']+[v for v in ALL if v!='timed']}
        direct={m:runs[m].result() for m in ALL}
    mapped=time.monotonic()
    trials=one(name,args.budget)
    bound=time.monotonic()
    rows={**direct}
    for r in trials.values():
        if r['mixed']:rows[r['mode']]=read(STORE/name/r['mode']/'metrics.json')
    winner=choose(rows,args.priority,list(rows))
    chosen=winner['mode']
    a,t=gains(rows['base'],winner)
    picked=time.monotonic()
    lib=cell_library()
    check=simulate(name,lib,True,extra=(chosen,))
    src=STORE/name/chosen
    rtl=CASES/name/'tc.v' if chosen=='base' else src/'candidate.v'
    if args.formal:
        evidence=[]
        for f in [rtl,src/'net.v']:
            evidence.append(dict(file=f.name,**prove_auto(CASES/name/'tc.v',f,f.name=='net.v')))
        save(out/'formal.csv',evidence)
    shutil.copyfile(rtl,out/'tc.v')
    shutil.copyfile(src/'net.v',out/'net.v')
    shutil.copyfile(STORE/name/'binding.json',out/'binding.json')
    save(out/'measurements.csv',[{k:r[k] for k in ['case','mode','area','tns','worst_slack']} for r in rows.values()])
    info=dict(case=name,priority=args.priority,chosen=chosen,area_gain_pct=a,tns_gain_pct=t,profile_map_sta_s=mapped-start,
              selection_with_io_sta_s=bound-mapped,solver_s=sum(r['solve_s'] for r in trials.values()),
              evaluation_s=picked-start,with_verification_s=time.monotonic()-start,vectors=check['vectors'],
              formal=args.formal,workers=args.j)
    (out/'decision.json').write_text(json.dumps(info,indent=2)+'\n')
    print(json.dumps(info,indent=2))
    print('Results:',out)
if __name__=='__main__':main()
