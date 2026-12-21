"""Mix output slices from existing mapped candidates, then physically recheck the result."""
from collections import defaultdict, Counter
from pathlib import Path
import json,hashlib,time,re,sys,math,argparse,csv,contextlib,os
from variants import ROOT,MODES,CASES,YOSYS
from v2_flow import STORE,RESULTS,eval_sta,area,link,run,names
from cone_mip import Binding,predict
ALL=tuple(MODES)+('timed','partial')
def read(f):
    return json.loads(f.read_bytes())

def segments(ports):
    """2-bit slices, widen if needed to limit the model size on wide modules."""
    spec=[]
    for name,port in ports.items():
        assert re.fullmatch(r'[a-zA-Z_]\w*',name),name
        assert port['direction'] in ('input','output') and not port.get('upto') and not port.get('offset')
        spec.append((name,port['direction'],len(port['bits'])))
    total=sum(n for p,d,n in spec if d=='output')
    step=max(2,math.ceil(total/64))
    slices=[(p,i,min(i+step,n)) for p,d,n in spec if d=='output' for i in range(0,n,step)]
    return spec,slices

def cone_info(d,metrics,digest):
    cache=d/'cones.json'
    if cache.exists():
        data=read(cache)
        if data.get('hash')==digest and data.get('version')==1:
            data['costs']={int(k):v for k,v in data['costs'].items()}
            return data
    design=read(d/'gates.json')['modules']
    prices={k:float(v['attributes']['area']) for k,v in design.items() if 'area' in v.get('attributes',{})}
    m=design['tc']
    spec,slices=segments(m['ports'])
    timing=read(d/'timing.json')
    # The public library uses scalar cell pins. A driver may have several outputs.
    drives={}; children=[]; costs=[]
    for cell in m['cells'].values():
        if cell['type']=='$scopeinfo':continue
        parent=[]
        for pin,bits in cell['connections'].items():
            if cell['port_directions'][pin]=='output':
                for b in bits:
                    assert type(b)==int and b not in drives
                    drives[b]=len(costs)
            else:
                assert cell['port_directions'][pin]=='input'
                parent.extend(b for b in bits if type(b)==int)
        costs.append(prices[cell['type']]); children.append(parent)
    # Compute all fanin supports by a single reverse topological propagation.
    downstream=[0]*len(children)
    for i,pins in enumerate(children):
        children[i]=[drives[b] for b in pins if b in drives]
        for g in children[i]: downstream[g]+=1
    masks=[0]*len(costs)
    lost=[]
    for i,(p,lo,hi) in enumerate(slices):
        signals=m['ports'][p]['bits']
        tardy=0.
        for j in range(lo,hi):
            b=signals[j]
            if b in drives:masks[drives[b]]|=1<<i
            pin=p if len(signals)==1 else f'{p}[{j}]'
            if pin not in timing and type(b)==int:raise ValueError((d,pin,'missing endpoint'))
            tardy+=max(0.,-timing.get(pin,[0.,0.])[1])
        lost.append(tardy)
    queue=[i for i,x in enumerate(downstream) if x==0]
    billed=defaultdict(float)
    while queue:
        i=queue.pop()
        if masks[i]:billed[masks[i]]+=costs[i]
        for g in children[i]:
            masks[g]|=masks[i]
            downstream[g]-=1
            if downstream[g]==0:queue.append(g)
    assert not any(downstream)
    assert abs(sum(billed.values())-metrics['area'])<1e-3,(d,sum(billed.values()),metrics)
    assert abs(sum(lost)+metrics['tns'])<.002+abs(metrics['tns'])*2e-6
    data=dict(version=1,hash=digest,spec=spec,slices=slices,costs=dict(billed),loss=lost,mode=d.name)
    cache.write_text(json.dumps(data))
    return data

def options_for(name):
    options=[]; seen=set(); metrics={}
    for mode in ALL:
        d=STORE/name/mode
        metrics[mode]=read(d/'metrics.json')
        with (d/'gates.json').open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
        if digest in seen:continue
        seen.add(digest)
        # A remap can reuse an identical gate graph with a different SDC.
        key = digest + ':' + hashlib.sha256((d/'timing.json').read_bytes()).hexdigest()
        options.append(cone_info(d,metrics[mode],key))
    for item in options:
        for k in ('spec','slices'):assert list(map(tuple,item[k]))==list(map(tuple,options[0][k]))
    return options,metrics

def combine(d,options,choices,rtl):
    # Output binding is static wiring, so it introduces no new runtime selector.
    spec=options[0]['spec']; slices=options[0]['slices']
    bus=lambda w:f'[{w-1}:0] ' if w>1 else ''
    widths={p:n for p,_,n in spec}
    with (d/('candidate.v' if rtl else 'mixed.v')).open('w') as f:
        for v in sorted(set(choices)):
            fn=d.parent/options[v]['mode']/('candidate.v' if rtl else 'net.v')
            text,ct=re.subn(r'(?m)^module tc\(',f'module impl_{v}(',fn.read_text())
            assert ct==1
            f.write(text+'\n')
        f.write('module tc('+','.join(p for p,_,_ in spec)+');\n')
        for p,io,n in spec:f.write(f'  {io} {bus(n)}{p};\n')
        for v in sorted(set(choices)):
            conn=[]
            for p,io,n in spec:
                name=p
                if io=='output':
                    name=f'v{v}_{p}'
                    f.write(f'  wire {bus(n)}{name};\n')
                conn.append(f'.{p}({name})')
            f.write(f'  impl_{v} u{v}('+','.join(conn)+');\n')
        for i,(p,lo,hi) in enumerate(slices):
            idx=f'[{hi-1}:{lo}]' if widths[p]>1 else ''
            f.write(f'  assign {p}{idx} = v{choices[i]}_{p}{idx};\n')
        f.write('endmodule\n')

def physical(d,options,choices):
    link(d)
    combine(d,options,choices,True)
    combine(d,options,choices,False)
    ys=('read_liberty -lib -ignore_miss_func cells.lib; read_verilog mixed.v; hierarchy -check -top tc; '
        'flatten; splitnets; rename -hide; opt_clean -purge; check -assert; stat -liberty cells.lib; '
        'write_verilog -noattr -noexpr -nohex -nodec net.v')
    (d/'flatten.ys').write_text(ys.replace('; ','\n')+'\n')
    log=run([YOSYS,'-Q','-T','-s','flatten.ys'],d)
    (d/'synth.log').write_text(log)
    a=area(log)
    estimated=predict(options,choices)[0]
    if abs(a-estimated)>.001:raise ValueError(f'union price mismatch {d}: {a} vs {estimated}')
    t,w=eval_sta(d)
    row=dict(case=d.parent.name,mode=d.name,area=a,tns=t,worst_slack=w)
    (d/'metrics.json').write_text(json.dumps(row))
    return row

def one(name,budget=.4):
    t0=time.perf_counter()
    options,rows=options_for(name)
    loaded=time.perf_counter()-t0
    sol=Binding(options)
    trials={}
    for priority in ['tns','area']:
        start=time.perf_counter()
        choices,status=sol.optimize(priority,budget)
        elapsed=time.perf_counter()-start
        modes=[options[i]['mode'] for i in choices]
        a,t=predict(options,choices)
        mixed=len(set(choices))>1
        mode=f'mix_{priority}'
        if mixed:
            row=physical(STORE/name/mode,options,choices)
        else:
            row=rows[modes[0]]
        trials[priority]=dict(case=name,priority=priority,mode=row['mode'],mixed=int(mixed),status=status,
             slices=sol.n,variants=sol.k,columns=len(sol.a),rows=len(sol.lower),area=row['area'],tns=row['tns'],
             worst_slack=row['worst_slack'],area_est=round(a,6),tns_est=round(-t,6),
             load_s=round(loaded,6),solve_s=round(elapsed,6),modes=','.join(modes))
    (STORE/name/'binding.json').write_text(json.dumps(trials,indent=1))
    return trials

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--ids',nargs='+')
    ap.add_argument('--split',choices=['pilot','holdout','both'],default='pilot')
    ap.add_argument('--wait',action='store_true')
    ap.add_argument('--force',action='store_true')
    ap.add_argument('--budget',type=float,default=.4)
    args=ap.parse_args()
    todo=args.ids or (names('pilot')+names('holdout') if args.split=='both' else names(args.split))
    if not all(re.fullmatch(r'case_\d{4}',n) for n in todo):raise ValueError('Invalid id')
    pending=list(todo)
    start=time.monotonic()
    while pending:
        ready=[n for n in pending if all((STORE/n/v/'metrics.json').exists() for v in ALL)]
        if not ready:
            if not args.wait or time.monotonic()-start>1800:raise RuntimeError('Missing measurements for '+str(pending))
            time.sleep(3);continue
        for n in ready:
            f=STORE/n/'binding.json'
            out=read(f) if f.exists() and not args.force else one(n,args.budget)
            pending.remove(n)
            print(len(todo)-len(pending),n,*[(k,r['mode'],r['area'],r['tns'],r['status']) for k,r in out.items()],flush=True)
