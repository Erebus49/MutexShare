"""Collect the complete atomic per-design output records for the offline audit."""
import gzip,json,hashlib,sys,os,shutil
from pathlib import Path
V=Path(__file__).resolve().parents[1]
R=V/'reports'
def collect(folder,name,count):
    data=R/folder
    out=R/'raw'/(name+'.jsonl.gz')
    paths=sorted(data.glob('case_*.json'))
    assert len(paths)==count and not list(data.glob('*.tmp'))
    with gzip.GzipFile(filename=str(out)+'.tmp',mode='wb',mtime=0) as gz:
        for p in paths:
            obj=json.loads(p.read_bytes())
            rec=obj.get('new',obj)
            assert p.stem==rec['case']+'-'+rec['scenario'] and rec['simulation']=='PASS'
            compact=json.dumps(obj,separators=(',',':')).encode()
            assert all(x not in compact for x in (b'/home/',b'password',b'PRIVATE KEY',b'@210.'))
            gz.write(compact+b'\n')
    Path(str(out)+'.tmp').replace(out)
    print(name,len(paths),hashlib.sha256(out.read_bytes()).hexdigest())
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    (R/'raw').mkdir(exist_ok=True)
    collect('paired98','paired98',196)
    if '--paired' not in sys.argv:
        collect('full','v5',10000)
