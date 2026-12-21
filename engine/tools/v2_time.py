"""Time a fixed stratified subsample with one fresh run per design, sequentially."""
import argparse
import csv
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from variants import ROOT, CASES


def sample():
    pools = defaultdict(list)
    for name in (ROOT / 'lock/holdout.txt').read_text().splitlines():
        src = (CASES / name / 'tc.v').read_text()
        kind = re.search(r'// operation: (\w+)', src)[1]
        pools[kind].append(name)
    assert sorted(map(len, pools.values())) == [5, 5, 10, 30]
    def order(name):
        return hashlib.sha256(('mutex-time-v2/' + name).encode()).digest()
    return sorted((name, kind) for kind, items in pools.items()
                  for name in sorted(items, key=order)[:len(items) // 5])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('output', type=Path)
    args = ap.parse_args()
    cpus = sorted(os.sched_getaffinity(0))
    if len(cpus) != 4:
        ap.error('Launch via taskset -c with four processors, preferably on different cores')
    dest = args.output.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    rows = []
    with (dest / 'timing.csv').open('w') as f:
        for name, kind in sample():
            out = dest / name
            t = time.monotonic()
            subprocess.run([sys.executable, ROOT / 'tools/v2_choose.py', name, out,
                            '-j', '4', '--priority', 'tns'], check=True,
                           cwd=ROOT, stdout=subprocess.DEVNULL)
            elapsed = time.monotonic() - t
            row = dict(**json.loads((out / 'decision.json').read_text()), kind=kind,
                       wall_s=elapsed, cpus=','.join(map(str, cpus)))
            if not rows:
                writer = csv.DictWriter(f, fieldnames=list(row), lineterminator='\n')
                writer.writeheader()
            writer.writerow(row)
            f.flush()
            rows.append(row)
            print(name, kind, row['chosen'], round(row['evaluation_s'], 3), round(elapsed, 3), flush=True)
    for key in ('profile_map_sta_s', 'solver_s', 'evaluation_s', 'wall_s'):
        vals = [r[key] for r in rows]
        print(key, 'mean', statistics.mean(vals), 'median', statistics.median(vals), 'max', max(vals))


if __name__ == '__main__':
    main()
