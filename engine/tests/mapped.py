"""Independently read back each saved RTL/netlist. Fail on timeout or black boxes."""
import argparse, csv, re, subprocess, tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def prove(gold,candidate,mapped):
    with tempfile.TemporaryDirectory() as t:
        wd=Path(t)
        (wd/'gold.v').symlink_to(gold)
        (wd/'impl.v').symlink_to(candidate)
        (wd/'cells.lib').symlink_to(ROOT/'cases/lib/gscl45nm.lib')
        ys=('read_liberty -ignore_miss_func cells.lib; ' if mapped else '')+(
            'read_verilog gold.v; rename tc golden; read_verilog impl.v; hierarchy -check; '
            'proc; miter -equiv -flatten golden tc miter; hierarchy -top miter; opt -full; '
            'check -assert; sat -verify -prove trigger 0 -timeout 40 miter')
        p=subprocess.run([ROOT/'local/bin/yosys','-Q','-T','-p',ys],text=True,
                         cwd=t,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=70)
        if p.returncode or 'no model found: SUCCESS' not in p.stdout:
            raise RuntimeError(str(candidate)+'\n'+p.stdout[-1600:])
        matches=re.search(r'Solving problem with (\d+) variables and (\d+) clauses',p.stdout)
        return matches[1],matches[2]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path,help='Directory written by tools/choose.py')
    a=parser.parse_args()
    folder=a.folder.resolve()
    with (folder/'measurements.csv').open() as fp: rows=list(csv.DictReader(fp))
    checks=[]
    for row in rows:
        case=row['case']
        gold=ROOT/'cases/case'/case/'tc.v'
        sub=folder/case/row['mode']
        for fn in ['candidate.v','net.v']:
            nv,nc=prove(gold,sub/fn,fn=='net.v')
            checks.append(dict(case=case,mode=row['mode'],file=fn,variables=nv,clauses=nc,sat='PASS'))
            print(case,row['mode'],fn,'PASS',flush=True)
    choice=re.search(r'chosen=(\w+)',(folder/'selection.txt').read_text())[1]
    for name in ('tc.v','net.v'):
        saved=folder/case/choice/('candidate.v' if name=='tc.v' else 'net.v')
        if choice=='base' and name=='tc.v':saved=gold
        assert saved.read_bytes()==(folder/name).read_bytes()
    with (folder/'proof.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(checks[0]),lineterminator='\n')
        w.writeheader();w.writerows(checks)
if __name__=='__main__':main()
