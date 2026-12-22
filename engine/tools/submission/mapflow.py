"""Common mapping backend for the reference and three candidate netlists."""
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YOSYS = ROOT/'local/bin/yosys'
PLUGIN = ROOT/'build/mutex_share.so'
LARGE = ROOT/'build/large_arith.so'

def run(args,wd):
    p=subprocess.run(['timeout','-k','10','240',*args],cwd=wd,stdout=subprocess.PIPE,
                     stderr=subprocess.STDOUT,text=True)
    if p.returncode or re.search(r'^(Error:|ERROR:)',p.stdout,re.M):
        raise RuntimeError(p.stdout[-2200:])
    return p.stdout

def eval_sta(d,net='net.v'):
    (d/'sta.tcl').write_text(f'read_liberty cells.lib\nread_verilog {net}\nlink_design tc\n'
        'read_sdc tc.sdc\nreport_tns -digits 6\nreport_worst_slack -digits 6\n'
        'report_checks -format end -group_count 100000 -digits 6 -no_line_splits\nexit\n')
    sta=run([ROOT/'deps/usr/bin/sta','-no_init','-exit','sta.tcl'],d)
    (d/'sta.log').write_text(sta)
    if 'Warning:' in sta or 'Error:' in sta:raise RuntimeError(sta[:1100])
    tns=float(re.search(r'^tns ([-\d.]+)',sta,re.M)[1])
    slack=float(re.search(r'^worst slack ([-\d.]+)',sta,re.M)[1])
    endpoints={}
    for port,required,arr,s in re.findall(r'^\s*(\S+) \(output\)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+\(',sta,re.M):
        if port in endpoints:raise ValueError(port)
        endpoints[port]=[float(arr),float(s)]
    if not endpoints or abs(sum(min(0,x[1]) for x in endpoints.values())-tns)>0.001+abs(tns)*2e-6:
        raise RuntimeError((d,tns,len(endpoints),sta[:1050]))
    (d/'timing.json').write_text(json.dumps(endpoints))
    return tns,slack

def area(log):
    assert 'of which used for sequential elements: 0.000000' in log
    return float(re.search(r'Chip area for module .*?:\s+([\d.]+)',log)[1])

def flow(mode, d, rtl, lib, sdc):
    d.mkdir(parents=True)
    (d/'tc.v').symlink_to(rtl)
    (d/'cells.lib').symlink_to(lib)
    if sdc is not None:
        (d/'tc.sdc').symlink_to(sdc)
        (d/'abc.constr').write_text('set_driving_cell BUFX2\nset_load 0.0\n')
        commands = ('strash; dretime; retime -o -D 600; map -D 600; cleanup; '
                    'buffer; upsize -D 600; dnsize -D 600; stime -p\n')
    else:
        commands = 'strash; dretime; map; cleanup\n'
    (d/'map.abc').write_text(commands)
    front = ''
    synth = 'synth -top tc -noabc'
    if mode != 'base':
        # Experimental modes are explicit controls, never evaluated in addition
        # to the four maps by the production entry point.
        act = {
            'pack_heap_tree_guard':'mutex_share -guard',
            'pack_heap_tree_native':'mutex_share',
            'pack_heap_tree_partial':'mutex_share -partial',
            'adaptive':'mutex_adapt',
            'demand_only':'mutex_adapt -demand',
            'early':'mutex_adapt -early',
            'compact':'mutex_adapt -compact',
            'wide':'mutex_adapt -wide',
            'flex':'mutex_adapt -wide' if sdc else 'mutex_adapt -compact',
        }[mode]
        front = act+'; opt_clean; balance_products; '
        synth += (' -run :fine; opt -fast -full; memory_map; opt -full; column_products; maccmap; '
                  'opt -full; read_liberty -lib -ignore_miss_func cells.lib; pack_compressors; '
                  'opt_clean; techmap; opt -fast; check -assert')
    abc = 'abc -liberty cells.lib'+(' -constr abc.constr' if sdc else '')+' -script map.abc'
    script = ('read_verilog tc.v; hierarchy -check -top tc; proc; opt_clean; '+front+
              'opt_clean; check -assert; write_verilog -noattr candidate.v; '+synth+'; '+abc+
              '; clean -purge; stat -liberty cells.lib; '
              'write_verilog -noattr -noexpr -simple-lhs -nohex -nodec net.v')
    if mode == 'base' and sdc:
        script += '; read_liberty -lib -ignore_miss_func cells.lib; write_json gates.json'
    (d/'run.ys').write_text(script.replace('; ','\n')+'\n')
    log=run([YOSYS,'-Q','-T','-m',PLUGIN,'-m',LARGE,'-s','run.ys'],d)
    (d/'synth.log').write_text(log)
    row = dict(mode=mode, area=area(log))
    if mode in ('adaptive','early','compact','wide','flex'):
        row['route']=re.search(r'Adaptive route: (\w+)',log)[1]
        short=re.search(r'Direct short products: (\d+)',log)
        if short:
            row['short']=int(short[1])
        found=re.search(r'Demand binding: products=(\d+) saved=(\d+) groups=(\d+) multifanout=(\d+) nodes=(\d+)',log)
        if found:
            row.update(dict(zip(('products','saved','groups','multifanout','nodes'),map(int,found.groups()))))
    if sdc:
        row['tns'],row['worst_slack']=eval_sta(d)
    return row
