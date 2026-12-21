"""Gate re-import and two-state functional validation for gscl45nm."""
import json
import re
import subprocess
from pathlib import Path

YOSYS=Path(__file__).resolve().parents[2]/'local/bin/yosys'

def read(path):
    return json.loads(path.read_bytes())


def run(cmd,wd):
    p=subprocess.run(cmd,cwd=wd,text=True,capture_output=True,timeout=120)
    if p.returncode or 'warning' in p.stderr.lower():
        raise RuntimeError((p.stderr[-1200:],p.stdout[-1200:]))
    return p.stdout

def oracle(wd,name,g,stimuli,rtl):
    sizes=lambda ports: sum(g.w[n] for n in ports)
    ni,no=sizes(g.ins),sizes(g.outs)
    (wd/'stim.mem').write_text(''.join(f'{s:x}\n' for s in stimuli))
    tb=['module tb;',f'reg [{ni-1}:0] mem[0:{len(stimuli)-1}]; integer j;']
    tb.extend(f'reg [{g.w[n]-1}:0] {n};' for n in g.ins)
    sources=[]
    for tag,source in rtl.items():
        body,count=re.subn(r'\bmodule\s+tc\s*\(',f'module dut_{tag}(',source)
        assert count==1,(name,tag)
        sources.append(body)
        tb.extend(f'wire [{g.w[n]-1}:0] {tag}_{n};' for n in g.outs)
        conns=[f'.{n}({n})' for n in g.ins]+[f'.{n}({tag}_{n})' for n in g.outs]
        tb.append(f'dut_{tag} u_{tag}('+','.join(conns)+');')
        tb.append(f'wire [{no-1}:0] y_{tag}='+'{'+','.join(tag+'_'+n for n in g.outs)+'};')
    tb+=['initial begin $readmemh("stim.mem",mem);',f'for(j=0;j<{len(stimuli)};j=j+1) begin',
         '{'+','.join(g.ins)+'}=mem[j]; #1;', 'if (^y_gold === 1\'bx) $fatal(1,"unknown output");']
    for tag in rtl:
        if tag!='gold': tb.append(f'if(y_gold !== y_{tag}) $fatal(1,"{name} {tag} %0d",j);')
    tb+=['$display("%h", y_gold); end end endmodule']
    (wd/'oracle.v').write_text('\n'.join(sources+tb))
    run(['iverilog','-g2012','-s','tb','-o','sim','oracle.v'],wd)
    gold=[int(v,16) for v in run(['vvp','sim'],wd).splitlines()]
    assert len(gold)==len(stimuli)
    return gold

def pack(ports,g,samples):
    """Use a Python integer as a lane vector at each signal bit."""
    result={}; k=0
    for n in reversed(ports):
        lane=[]
        for _ in range(g.w[n]):
            lane.append(int(''.join('1' if (v>>k)&1 else '0' for v in reversed(samples)),2))
            k+=1
        result[n]=lane
    return result

def gate_function(cell,pin,ins):
    """gscl45nm combinational functions, including the inverting MUX2X1."""
    a=ins['A']
    if cell in ('INVX1','INVX2','INVX4','INVX8'):return ~a
    if cell in ('BUFX2','BUFX4','CLKBUF1','CLKBUF2','CLKBUF3'):return a
    b=ins['B']
    if cell in ('AND2X1','AND2X2'):return a&b
    if cell in ('OR2X1','OR2X2'):return a|b
    if cell=='XOR2X1':return a^b
    if cell=='XNOR2X1':return ~(a^b)
    if cell=='NAND2X1':return ~(a&b)
    if cell=='NOR2X1':return ~(a|b)
    if cell=='HAX1':
        assert pin in ('YC','YS')
        return (a&b) if pin=='YC' else (a^b)
    if cell=='MUX2X1':return ~((ins['S']&a)|(~ins['S']&b))
    c=ins['C']
    if cell=='NAND3X1':return ~(a&b&c)
    if cell=='NOR3X1':return ~(a|b|c)
    if cell=='AOI21X1':return ~((a&b)|c)
    if cell=='OAI21X1':return ~((a|b)&c)
    if cell=='AOI22X1':return ~((a&b)|(c&ins['D']))
    if cell=='FAX1':
        assert pin in ('YC','YS')
        return ((a&b)|(b&c)|(a&c)) if pin=='YC' else (a^b^c)
    raise ValueError(cell)

def check_net(wd,name,mode,path,inputs,outputs,count):
    link=wd/'net.v'
    if link.is_symlink():link.unlink()
    link.symlink_to(path)
    ys=('read_liberty -lib -ignore_miss_func cells.lib; read_verilog net.v; '
        'hierarchy -check -top tc; check -assert; write_json net.json')
    run([YOSYS,'-QTq','-p',ys],wd)
    tc=read(wd/'net.json')['modules']['tc']
    ports=tc['ports']
    assert set(ports)==set(inputs)|set(outputs)
    mask=(1<<count)-1
    values={'0':0,'1':mask}
    for n,stream in inputs.items():
        assert ports[n]['direction']=='input'
        for i,word in zip(ports[n]['bits'],stream,strict=True):
            assert i not in values
            values[i]=word
    drivers={}
    for cell in tc['cells'].values():
        ins={}
        assert cell['type']!='$scopeinfo'
        for pin,bits in cell['connections'].items():
            direction=cell['port_directions'][pin]
            if direction=='output' and not bits:continue
            assert len(bits)==1
            net=bits[0]
            if direction=='input':ins[pin]=net
            else:
                assert direction=='output' and net not in drivers and net not in values
                drivers[net]=(cell['type'],pin,ins)
    def evaluate(i):
        if i in values:return values[i]
        typ,pin,ports=drivers[i]
        args={n:evaluate(v) for n,v in ports.items()}
        v=gate_function(typ,pin,args)&mask
        values[i]=v
        return v
    for n,stream in outputs.items():
        assert ports[n]['direction']=='output'
        for k,(bit,want) in enumerate(zip(ports[n]['bits'],stream,strict=True)):
            diff=want^evaluate(bit)
            if diff:
                raise ValueError((name,mode,n,k,'first failing vector',(diff&-diff).bit_length()-1))
