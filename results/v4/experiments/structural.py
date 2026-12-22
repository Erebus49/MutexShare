"""Functional checks of real rewrites and forbidden combinations, including cross-output uses."""
from pathlib import Path
import re, tempfile, csv, subprocess
from scan import V4, E
tests=[]
def test(label,body,saved,fan=0):
 tests.append((label,body,saved,fan))
head='wire [5:0] p=a*b, q=c*d; '
test('shared_pair',head+'assign y=s?p:q; assign z=s?p+1:q+1;',1,2)
test('overlap',head+'assign y=s?p:q; assign z=t?p:q;',0)
test('direct_output',head+'assign y=s?p:q; assign z=p;',0)
test('same_leaf',head+'assign y=s?p:q; assign z=t?p+q:0;',0)
test('external_bit',head+'assign y=s?p:q; assign z=p[1];',0)
test('kept','(* keep *) wire [5:0] p=a*b;wire [5:0] q=c*d;assign y=s?p:q; assign z=0;',0)
test('duplicated_use',head+'assign y=s?p+p:q-q; assign z=s?p:d;',1,2)
test('operator_select',head+'assign y=p[0]?p:q; assign z=0;',0)
test('arithmetic_fanout',head+'assign y=s?(t?p:p+c):(t?q:q-b);assign z=s?a:q;',1,2)
test('opaque_enable',head+'wire [5:0] r=a*d;assign y=s?p:t?q:r;assign z=(s?p:0)+(!s&&!t?r:0);',1,1)
test('three_products',head+'wire [5:0] r=a*d; assign y=s?p:t?q:r;assign z=s?p+1:t?q+2:r+3;',2,3)
test('part_select',head+'assign y=s?{p[3:0],p[1:0]}:q;assign z=s?p[4]:q[5];',1,2)
test('guarded_default',head+'''reg [5:0] u;
always @* case ({s,t}) 2'b00:u=p;2'b01:u=q;2'b10:u=p+1;default:u=q+2;endcase
assign y=u;assign z=0;''',1,2)
test('signed','wire signed [5:0] p=$signed(a)*$signed(b), q=$signed(c)*$signed(d);assign y=s?p:q;assign z=s?p+2:q-1;',1,2)
test('sign_mismatch','wire [5:0] p=$signed(a)*$signed(b), q=c*d;assign y=s?p:q;assign z=0;',0)
test('mixed_widths','wire [1:0] p=a[1:0]*b[1:0];wire [5:0] q=c*d;assign y=s?{4\'b0,p}:q;assign z=s?p+1:q+1;',1,2)
test('one_common_input','wire [5:0] p=a*b,q=a*d;assign y=s?p:q;assign z=s?p+2:q-1;',1,2)
def run_case(label,body,saved,fan):
 src='module tc(input [2:0] a,b,c,d,input s,t, output [5:0] y,z);'+body+'endmodule\n'
 with tempfile.TemporaryDirectory(dir=V4/'tmp') as temp:
  wd=Path(temp)
  (wd/'tc.v').write_text(src)
  ys=('read_verilog tc.v; hierarchy -top tc; proc; opt_clean; check -assert; copy tc gold; '
      'mutex_adapt -demand tc; opt_clean; check -assert; '
      'miter -equiv -flatten gold tc miter; hierarchy -top miter; opt -full; check -assert; '
      'sat -verify -prove trigger 0 -timeout 15 miter')
  pr=subprocess.run([E/'local/bin/yosys','-QT','-m',E/'build/mutex_share.so','-p',ys],cwd=wd,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=25)
  assert pr.returncode==0 and 'no model found: SUCCESS' in pr.stdout,(label,pr.stdout[-900:])
  found=re.search(r'Demand binding: products=(\d+) saved=(\d+) groups=(\d+) multifanout=(\d+)',pr.stdout)
  n=int(found[2]) if found else 0
  multi=int(found[4]) if found else 0
  assert n==saved and multi>=fan,(label,n,multi, saved,fan)
  return dict(test=label,saved=n,multifanout=multi,sat='PASS')
if __name__=='__main__':
 checks=[run_case(*t) for t in tests]
 with (V4/'reports/structural.csv').open('w') as f:
  w=csv.DictWriter(f,fieldnames=checks[0]);w.writeheader();w.writerows(checks)
 print('PASS',len(checks),'formal checks')
