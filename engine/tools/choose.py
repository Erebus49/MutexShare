"""Run a paired comparison, save all netlists and export a selected implementation."""
import argparse, re, shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from analyze import choose, gains, report, save
from bench import job
from variants import CASES, MODES

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('case',help='e.g. 4115 or case_4115')
    ap.add_argument('out',type=Path,help='new output directory')
    ap.add_argument('--priority',choices=['area','tns','strict'],default='area')
    ap.add_argument('-j',type=int,default=4)
    args=ap.parse_args()
    case='case_'+args.case.removeprefix('case_').zfill(4)
    if not re.fullmatch('case_[0-9]{4}',case) or not (CASES/case/'tc.v').is_file():ap.error('Unknown case')
    if args.out.exists():ap.error('Output directory already exists. Choose a fresh path.')
    if args.j<1:ap.error('At least one worker is required')
    out=args.out.resolve()
    (out/case).mkdir(parents=True)
    with ThreadPoolExecutor(args.j) as pool:
        values=list(pool.map(lambda v:job((case,v),out),MODES))
    rows={r['mode']:r for r in values}
    save(out/'measurements.csv',values)
    report({case:rows},out/'comparison')
    winner=choose(rows,args.priority)
    which=winner['mode']
    rtl=out/case/which/'candidate.v' if which!='base' else CASES/case/'tc.v'
    shutil.copyfile(rtl,out/'tc.v')
    shutil.copyfile(out/case/which/'net.v',out/'net.v')
    a,t=gains(rows['base'],winner)
    summary=f"{case} priority={args.priority} chosen={which} area_gain_pct={a:.6f} tns_gain_pct={t}\n"
    (out/'selection.txt').write_text(summary)
    print(summary,end='')

if __name__=='__main__':main()
