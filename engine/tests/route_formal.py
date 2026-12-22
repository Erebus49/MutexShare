"""Exercise all four V5 paths after mapping and formally check two-state equivalence."""
import csv,sys,tempfile,subprocess,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from mapped import ROOT,prove
sys.path.insert(0,str(ROOT/'tools/submission'))
from mapflow import flow

tests=[]
def test(name,body):tests.append((name,body))
head='wire [5:0] p=a*b, q=c*d; '
test('shared_pair',head+'assign y=s?p:q; assign z=s?p+1:q+1;')
test('overlap',head+'assign y=s?p:q; assign z=t?p:q;')
test('direct_output',head+'assign y=s?p:q; assign z=p;')
test('same_leaf',head+'assign y=s?p:q; assign z=t?p+q:0;')
test('external_bit',head+'assign y=s?p:q; assign z=p[1];')
test('kept','(* keep *) wire [5:0] p=a*b;wire [5:0] q=c*d;assign y=s?p:q; assign z=0;')
test('duplicated_use',head+'assign y=s?p+p:q-q; assign z=s?p:d;')
test('operator_select',head+'assign y=p[0]?p:q; assign z=0;')
test('arithmetic_fanout',head+'assign y=s?(t?p:p+c):(t?q:q-b);assign z=s?a:q;')
test('opaque_enable',head+'wire [5:0] r=a*d;assign y=s?p:t?q:r;assign z=(s?p:0)+(!s&&!t?r:0);')
test('three_products',head+'wire [5:0] r=a*d; assign y=s?p:t?q:r;assign z=s?p+1:t?q+2:r+3;')
test('part_select',head+'assign y=s?{p[3:0],p[1:0]}:q;assign z=s?p[4]:q[5];')
test('guarded_default',head+'''reg [5:0] u;
always @* case ({s,t}) 2'b00:u=p;2'b01:u=q;2'b10:u=p+1;default:u=q+2;endcase
assign y=u;assign z=0;''')
test('signed','wire signed [5:0] p=$signed(a)*$signed(b), q=$signed(c)*$signed(d);assign y=s?p:q;assign z=s?p+2:q-1;')
test('sign_mismatch','wire [5:0] p=$signed(a)*$signed(b), q=c*d;assign y=s?p:q;assign z=0;')
test('mixed_widths','wire [1:0] p=a[1:0]*b[1:0];wire [5:0] q=c*d;assign y=s?{4\'b0,p}:q;assign z=s?p+1:q+1;')
test('one_common_input','wire [5:0] p=a*b,q=a*d;assign y=s?p:q;assign z=s?p+2:q-1;')
test('cross_terms','assign y=s?a+c:b+a;assign z=t?d+c:a+c;')
test('signs','assign y=s?a-b-c+d:t?d-b+a-c:c+a;assign z=t?a-(b+c):a+b+c;')
test('subexpressions','assign y=s?c+(a+d):t?d+(b+c):a+c+d;assign z=s?a+b+c:d+c+b;')
test('chain','assign y=s?a*b*c*d:t?a*c*c*b:d*b*a*c;assign z=t?a+b:c+d;')
test('early_product','assign y=s?a*b:c*d;assign z=t?a+c:b+d;')
test('constant','assign y=s?3*a:b*5;assign z=t?c*6:d*7;')
test('kept_sum','(* keep *) wire [5:0] q=a+b;assign y=t?q:(a+d);assign z=s?q:(b+d);')
test('truncated','wire [2:0] q=a+b;wire [2:0] p=c+d;assign y=t?q+a:p+b;assign z=s?p+a:q+d;')
test('long_sum','assign y=s?((a+b)+(c+d)):t?((a+b)+(d+b)):((c+b)+(c+a));assign z=s?a+c:d+a;')
test('mixed_ops','assign y=s?a*b+c*d:t?c*d-b:a*c;assign z=t?a*d:a*c+b;')

def check(job):
    (name,body),scene,mode=job
    with tempfile.TemporaryDirectory() as t:
        wd=Path(t)
        rtl=wd/'tc.v'
        rtl.write_text('module tc(input [2:0] a,b,c,d,input s,t, output [5:0] y,z);'+body+'endmodule\n')
        sdc=None
        if scene!='free':
            sdc=wd/'tc.sdc'
            val='0.39' if scene=='late' else '0.01'
            lines=['create_clock -name vclk -period 1.0']
            for p in 'abcdst':
                lines.append('set_input_delay '+(val if p in 'st' else '0.2')+' -clock vclk [get_ports '+p+']')
            lines.append('set_output_delay 0.2 -clock vclk [all_outputs]')
            sdc.write_text('\n'.join(lines)+'\n')
        d=wd/'impl'
        r=flow(mode,d,rtl,ROOT/'cases/lib/gscl45nm.lib',sdc)
        variables,clauses=prove(rtl,d/'net.v',True)
        return dict(test=name,inputs=scene,mode=mode,route=r.get('route',''),short=r['short'],
                    pooled=r.get('pooled',0),held=r.get('held',0),aligned=r.get('aligned',0),
                    binding=r.get('saved',0),variables=variables,clauses=clauses,
                    rtl=hashlib.sha256((d/'candidate.v').read_bytes()).hexdigest(),status='PASS')

if __name__=='__main__':
    jobs=[(test,sc,m) for test in tests for sc in ['free','early','late']
          for m in ('arrival','guard','native','flex') if m=='arrival' or sc!='late']
    with ThreadPoolExecutor(3) as pool:
        results=list(pool.map(check,jobs))
    switches=[name for name,_ in tests if len({r['rtl'] for r in results if r['test']==name and
              r['mode']=='arrival' and r['inputs']!='free'})>1]
    dest=ROOT/'reports'
    dest.mkdir(exist_ok=True)
    with (dest/'routes.csv').open('w') as f:
        out=csv.DictWriter(f,fieldnames=results[0],lineterminator='\n')
        out.writeheader()
        out.writerows(results)
    print('PASS',len(results),'mapped SAT checks, early vs late changes',len(switches),switches)
    assert switches and all(any(r[key] for r in results) for key in ('short','pooled','held','aligned','binding'))
