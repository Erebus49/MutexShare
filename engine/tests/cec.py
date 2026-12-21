"""Yosys SAT, with per-output ABC CEC only if the SAT proof times out."""
import re
import subprocess
import tempfile
from pathlib import Path
from mapped import prove, ROOT


def partitioned(gold, candidate, mapped):
    with tempfile.TemporaryDirectory() as t:
        wd = Path(t)
        (wd / 'cells.lib').symlink_to(ROOT / 'cases/lib/gscl45nm.lib')
        counts = []
        for key, design in (('gold', gold), ('impl', candidate)):
            (wd / f'{key}.v').symlink_to(design.resolve())
            load = 'read_liberty -ignore_miss_func cells.lib; ' if mapped and key == 'impl' else ''
            script = (load + f'read_verilog {key}.v; hierarchy -check -top tc; proc; flatten; '
                      f'synth -flatten -noabc -top tc; aigmap; clean; check -assert; '
                      f'write_aiger -symbols {key}.aig')
            subprocess.run([ROOT / 'local/bin/yosys', '-QTq', '-p', script],
                           check=True, cwd=wd, timeout=120)
            with (wd / f'{key}.aig').open('rb') as fh:
                head = fh.readline().split()
            assert head[0] == b'aig' and head[3] == b'0' and int(head[4]) > 0
            counts.append((int(head[2]), int(head[4])))
        if counts[0] != counts[1]:
            raise RuntimeError(f'Input/output mismatch {counts}')
        proc = subprocess.run([ROOT / 'deps/usr/bin/yosys-abc', '-c',
                               'cec -T 30 -P 1 gold.aig impl.aig'],
                              text=True, cwd=wd, timeout=120, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        outputs = counts[0][1]
        # ABC can certify all outputs upfront if the two AIGs strash identically.
        if proc.stdout.rstrip().endswith('Networks are equivalent after structural hashing.'):
            return outputs
        finished = [(int(n), int(k)) for n, k in re.findall(
            r'Finished part\s+(\d+) \(out of\s+(\d+)\)', proc.stdout)]
        if (finished != [(j, outputs) for j in range(1, outputs + 1)] or
                not re.search(r'^Networks are equivalent\.\s*$', proc.stdout, re.M)):
            raise RuntimeError(f'ABC CEC did not establish equivalence for {candidate}\n' + proc.stdout[-1500:])
        return outputs


def prove_auto(gold, candidate, mapped):
    try:
        nv, nc = prove(gold, candidate, mapped)
        return dict(method='Yosys SAT', variables=nv, clauses=nc, outputs='', status='PASS')
    except RuntimeError as e:
        if 'proof did time out!' not in str(e):
            raise
    outputs = partitioned(gold, candidate, mapped)
    return dict(method='SAT timeout, ABC CEC', variables='', clauses='', outputs=outputs, status='PASS')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as td:
        a, b = Path(td) / 'reference.v', Path(td) / 'broken.v'
        a.write_text("module tc(input [1:0] x, output [1:0] y); assign y = ~x; endmodule\n")
        b.write_text("module tc(input [1:0] x, output [1:0] y); assign y = x ^ 2'b10; endmodule\n")
        assert partitioned(a, a, False) == 2
        try:
            partitioned(a, b, False)
        except RuntimeError as error:
            if 'NOT EQUIVALENT' not in str(error).upper():
                raise
        else:
            raise AssertionError('ABC check incorrectly accepted a one-bit error')
        print('PASS: ABC accepted equal outputs and rejected a one-bit mismatch')
