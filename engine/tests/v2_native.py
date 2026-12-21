"""Exercise partial precomputation, signed/narrow results, timing and fanout barriers."""
from pathlib import Path
import re, tempfile,subprocess,csv
ROOT=Path(__file__).resolve().parents[1]
def run(top,mode):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)
        (p/'in.v').write_text((ROOT/'tests/fixtures.v').read_text())
        # A deterministic artificial order exercises the scheduler on every fixture.
        (p/'arrivals.txt').write_text(''.join(f'msprobe_{i}{suffix} {100+((i*177+k*299)%1500)}\n'
            for i in range(80) for k,suffix in enumerate(['']+[f'[{j}]' for j in range(16)])))
        arg='-partial' if mode=='partial' else '-timed arrivals.txt'
        ys=(f'read_verilog in.v; hierarchy -top {top}; proc; opt_clean; copy {top} gold; '
            f'mutex_share {arg} {top}; opt_clean; check -assert; '
            f'miter -equiv -flatten gold {top} m; hierarchy -top m; opt -full; '
            'check -assert; sat -verify -prove trigger 0 -timeout 30 m')
        pr=subprocess.run([ROOT/'yosys-ms','-QT','-p',ys],cwd=d,capture_output=True,text=True,timeout=50)
        if pr.returncode or 'no model found: SUCCESS' not in pr.stdout:raise RuntimeError(pr.stdout[-1000:]+pr.stderr)
        r=int(re.search(r'rewritten=(\d+)',pr.stdout)[1])
        if mode=='partial':
            early=int(re.search(r'Partial reduction: (\d+)',pr.stdout)[1])
            if top=='signed_mul':assert early==2
            if top in ['kept','external_use']:assert r==0
        else:early=0
        return dict(module=top,mode=mode,precomputed=early,rewritten=r,sat='PASS')
if __name__=='__main__':
    rows=[run(top,mode) for top in re.findall(r'^module (\w+)\(',(ROOT/'tests/fixtures.v').read_text(),re.M)
          for mode in ['timed','partial']]
    assert len(rows)==18 and all(any(r['mode']==mode and r['rewritten'] for r in rows) for mode in ['partial','timed'])
    (ROOT/'reports/v2').mkdir(exist_ok=True,parents=True)
    with (ROOT/'reports/v2/native_formal.csv').open('w') as f:
        wr=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        wr.writeheader();wr.writerows(rows)
    print('PASS:',len(rows),'native SAT checks')
