"""Check a fresh source extraction locally with the existing package cache."""
import re,tarfile,tempfile,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
for url in re.findall(r'\]\(([^)]+)\)',(root/'README.md').read_text()):
    if not url.startswith('http'): assert (root/url).is_file(),url
with tempfile.TemporaryDirectory(dir=root/'build') as t:
    with tarfile.open(root/'artifacts/yosys-mutex-v0.52-v3-src.tar.gz') as archive:
        names=archive.getnames()
        assert all('/.git/' not in n and not n.endswith('.git') and not n.endswith('.pyc') for n in names)
        print('Archive members',len(names),flush=True)
        archive.extractall(t,filter='data')
    path=Path(t).resolve()/'yosys-mutex'
    for name in ('README.md','V2.md','LARGE.md'):
        for url in re.findall(r'\]\(([^)]+)\)',(path/name).read_text()):
            if not url.startswith('http'): assert (path/url).is_file(),url
    (path/'cases').symlink_to(root/'cases')
    (path/'deps').mkdir()
    (path/'deps/pkgs').symlink_to(root/'deps/pkgs')
    subprocess.run(['tools/setup.sh'],cwd=path,check=True)
    assert (path/'deps/usr/lib/x86_64-linux-gnu/ivl/ivl').is_file()
    subprocess.run(['bash','-c','source env.sh && make -s -C yosys CONFIG=gcc echo-git-rev'],cwd=path,check=True)
    subprocess.run(['make','build/test-closure'],cwd=path,check=True)
    subprocess.run(['build/test-closure'],cwd=path,check=True)
    subprocess.run(['python3','tools/analyze.py'],cwd=path,check=True,stdout=subprocess.DEVNULL)
    for f in ['reports/pilot_decisions.csv','reports/pilot_summary.csv']:
        assert (path/f).read_bytes()==(root/f).read_bytes()
    subprocess.run(['bash','-c','source env.sh && python3 tests/binding.py && python3 tools/v2_report.py --from-csv'],cwd=path,check=True,stdout=subprocess.DEVNULL)
    for f in (root/'reports/v2').glob('*.csv'):
        assert (path/'reports/v2'/f.name).read_bytes()==f.read_bytes()
    subprocess.run(['sha256sum','-c','--quiet','lock/scale/method.sha256'],cwd=path,check=True)
    subprocess.run(['make','large-report'],cwd=path,check=True,stdout=subprocess.DEVNULL)
    for f in (root/'reports/scale').glob('*.csv'):
        assert (path/'reports/scale'/f.name).read_bytes()==f.read_bytes()
    print('Source bundle and recomputed reports OK')
