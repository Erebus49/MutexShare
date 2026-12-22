"""One-command quality recheck. No design tools, archived wall times are never scored."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import csv, json, sys,hashlib
from compare import compare
import ablate
def verify():
    if not __debug__:raise RuntimeError('Verification requires assertions')
    folder=Path(__file__).resolve().parents[1]/'reports'
    v3=folder/'raw/pairs.jsonl.gz';fresh=folder/'raw/fresh.jsonl.gz'
    with TemporaryDirectory() as td:
        tmp=Path(td)
        compare(SimpleNamespace(v3=v3,fresh=fresh,data=folder,out=tmp,delta=True,full=True))
        ablate.run(v3,folder,tmp)
        for name in ['audit.json','quality.csv','summary.csv','ablation.csv','quartiles.csv']:
            assert (tmp/name).read_bytes()==(folder/name).read_bytes(),name
    def read(name):
        with (folder/name).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
    rows={(r['case'],r['scenario']):r for r in read('quality.csv')}
    for fn,n,tag in [('structural.csv',17,'sat'),('end_to_end.csv',34,'status'),('short_formal.csv',154,'status')]:
        records=read(fn)
        assert len(records)==n and all(r[tag]=='PASS' for r in records)
    probes=read('public_cec.csv')
    assert len(probes)==8 and all(r['rtl_cec']=='PASS' for r in probes)
    failed={(r['case'],r['scenario']) for r in probes if r['gate_cec']!='PASS'}
    assert failed=={('case_1551',s) for s in ['sdc','free']}
    assert all(rows[r['case'],r['scenario']]['v4_net']==r['net_sha256'] for r in probes)
    proofs=json.loads((folder/'proof_1551.json').read_bytes())
    assert {(r['case'],r['scenario']) for r in proofs}==failed and len(proofs)==2
    for r in proofs:
        assert r['net']==rows[r['case'],r['scenario']]['v4_net']
        assert len(r['abc_checks'])==5 and all(x=='PASS' for x in r['abc_checks'].values())
    print('PASS: archived data and derived tables agree. Recorded proof statuses checked, proofs not rerun.')
if __name__=='__main__':verify()
