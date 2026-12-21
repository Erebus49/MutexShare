"""Independently check the bit-parallel gate model against Icarus and the actual Liberty file."""
from pathlib import Path
import re
import tempfile
from large_bits import gate_function,run,ROOT,YOSYS
from analyze import save

lib=ROOT/'cases/lib/gscl45nm.lib'
cells={}
for section in lib.read_text().split('\ncell (')[1:]:
    name=section.split(')')[0]
    if name.startswith(('DFF','LATCH','TBUF')):continue
    pins=re.findall(r'pin\((\w+)\)\s*\{\s*direction\s*:\s*(input|output)',section)
    cells[name]=([p for p,d in pins if d=='input'],[p for p,d in pins if d=='output'])
assert {'HAX1','FAX1','MUX2X1'}<=cells.keys()
with tempfile.TemporaryDirectory() as tmp:
    wd=Path(tmp)
    (wd/'cells.lib').symlink_to(lib)
    run([YOSYS,'-QTq','-p','read_liberty -ignore_miss_func cells.lib; write_verilog -noattr cells.v'],wd)
    tb=['module tb;', 'reg [3:0] in; integer j;']
    checks=[]
    for cell,(inputs,outputs) in cells.items():
        assert inputs and outputs and len(inputs)<=4
        conn=[f'.{p}(in[{i}])' for i,p in enumerate(inputs)]
        for pin in outputs:
            tb.append(f'wire {cell}_{pin};')
            conn.append(f'.{pin}({cell}_{pin})')
            checks.append((cell,pin,inputs))
        tb.append(f'{cell} u_{cell}('+','.join(conn)+');')
    tb+=['initial for(j=0;j<16;j=j+1) begin in=j; #1;',
         '$display("%b",{'+','.join(f'{c}_{p}' for c,p,_ in checks)+'}); end endmodule']
    (wd/'tb.v').write_text('\n'.join(tb))
    run(['iverilog','-g2012','-s','tb','-o','sim','tb.v','cells.v'],wd)
    lines=run(['vvp','sim'],wd).splitlines()
    assert len(lines)==16
    rows=[]
    for col,(cell,pin,inputs) in enumerate(checks):
        for j,line in enumerate(lines):
            ins={i:(j>>k)&1 for k,i in enumerate(inputs)}
            got=gate_function(cell,pin,ins)&1
            assert got==int(line[col]),(cell,pin,j,line[col],got)
        rows.append(dict(cell=cell,output=pin,patterns=1<<len(inputs),status='PASS'))
    save(ROOT/'reports/scale/cell_truth.csv',rows)
    print('PASS',len(cells),'library cells,',len(rows),'output functions')
