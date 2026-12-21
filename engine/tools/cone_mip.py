"""A small binary model for output binding with common-fanin costs, via the HiGHS C API."""
from pathlib import Path
import ctypes as ct
import math
from collections import defaultdict

LIB=Path(__file__).resolve().parents[1]/'deps/usr/lib/x86_64-linux-gnu/libhighs.so.1'
H=ct.CDLL(str(LIB))
I,D,P,S=ct.c_int,ct.c_double,ct.c_void_p,ct.c_char_p
def api(name,ret,*args):
    fn=getattr(H,'Highs_'+name)
    fn.argtypes=args; fn.restype=ret
    return fn
create=api('create',P)
destroy=api('destroy',None,P)
model=api('passMip',I,P,I,I,I,I,I,D,P,P,P,P,P,P,P,P,P)
set_bool=api('setBoolOptionValue',I,P,S,I)
set_int=api('setIntOptionValue',I,P,S,I)
set_dbl=api('setDoubleOptionValue',I,P,S,D)
set_start=api('setSolution',I,P,P,P,P,P)
solve=api('run',I,P)
status=api('getModelStatus',I,P)
get_info=api('getIntInfoValue',I,P,S,P)
get_sol=api('getSolution',I,P,P,P,P,P)

def check(code):
    if code<0:raise RuntimeError(f'HiGHS API error {code}')
def array(ty,vals):
    return (ty*len(vals))(*vals)

def indexes(mask):
    while mask:
        low=mask & -mask
        yield low.bit_length()-1
        mask^=low

def predict(options,choices):
    selected=defaultdict(int)
    for bit,v in enumerate(choices):selected[v]|=1<<bit
    area=sum(cost for v,bits in selected.items() for support,cost in options[v]['costs'].items()
             if support & bits)
    late=sum(options[v]['loss'][bit] for bit,v in enumerate(choices))
    return area,late

class Binding:
    """Exactly one candidate per output slice. Pay a gate once for each union of cones."""
    def __init__(self,options):
        self.options=options
        self.n=len(options[0]['loss']); n=self.n
        self.k=k=len(options)
        self.a=[]; self.t=[]; self.groups=[]
        self.lower=[];self.upper=[];self.start=[];self.idx=[];self.val=[]
        for opt in options:
            assert len(opt['loss'])==n
            self.a.extend([0.0]*n);self.t.extend(opt['loss'])
        for o in range(n):
            self.row([(v*n+o,1) for v in range(k)],1,1)
        for v,opt in enumerate(options):
            for support,cost in sorted(opt['costs'].items()):
                owners=tuple(v*n+b for b in indexes(support))
                if len(owners)==1:
                    self.a[owners[0]]+=cost
                    continue
                # Continuous [0,1] activation is exact at integral assignments:
                # x_i <= y for every i and y <= sum_i x_i.
                y=len(self.a)
                self.a.append(cost);self.t.append(0.0)
                self.groups.append(owners)
                for x in owners:self.row([(x,1),(y,-1)],-1,0)
                self.row([(y,1)]+[(x,-1) for x in owners],-len(owners),0)
        A,T=predict(options,[0]*n)
        self.A=A;self.T=T
        self.row([(i,c) for i,c in enumerate(self.a) if c],0,A+1e-6)
        self.row([(i,c) for i,c in enumerate(self.t) if c],0,T+1e-7)
        self.start.append(len(self.idx))
        self.mat=(array(D,[0.]*len(self.a)),array(D,[1.]*len(self.a)),
                  array(D,self.lower),array(D,self.upper),array(I,self.start),
                  array(I,self.idx),array(D,self.val),array(I,[1]*(k*n)+[0]*len(self.groups)))
    def row(self,terms,low,up):
        self.start.append(len(self.idx))
        self.lower.append(low);self.upper.append(up)
        for i,c in terms:self.idx.append(i);self.val.append(c)
    def optimize(self,priority,budget=.40):
        n,k=self.n,self.k
        coefA,coefT=(1.,1e-5) if priority=='area' else (1e-5,1.)
        costs=[10000*(coefA*a/self.A+coefT*t/max(self.T,1.)) for a,t in zip(self.a,self.t)]
        def merit(labels):
            a,t=predict(self.options,labels)
            if a>self.A+2e-6 or t>self.T+1e-6:return float('inf')
            return coefA*a/self.A+coefT*t/max(self.T,1.)
        initial=min(([v]*n for v in range(k)),key=merit)
        warm=[float(v==initial[o]) for v in range(k) for o in range(n)]
        warm.extend(max(warm[i] for i in group) for group in self.groups)
        h=create()
        try:
            check(set_bool(h,b'output_flag',0))
            check(set_int(h,b'threads',1)); check(set_int(h,b'random_seed',23))
            check(set_dbl(h,b'mip_rel_gap',1e-10))
            check(set_dbl(h,b'time_limit',budget))
            check(model(h,len(costs),len(self.lower),len(self.idx),2,1,0.,array(D,costs),*self.mat))
            check(set_start(h,array(D,warm),None,None,None))
            check(solve(h))
            code=status(h)
            st=I()
            check(get_info(h,b'primal_solution_status',ct.byref(st)))
            if st.value!=2:return initial,code
            sol=(D*len(costs))()
            check(get_sol(h,sol,None,None,None))
            labels=[]
            for o in range(n):
                active=[v for v in range(k) if sol[v*n+o]>.5]
                if len(active)!=1:return initial,code
                labels.append(active[0])
            if merit(labels)>merit(initial)+1e-8:return initial,code
            return labels,code
        finally:destroy(h)
