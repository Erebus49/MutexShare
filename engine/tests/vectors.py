"""Public-generator parser used only for test stimulus, never by the native optimizer."""
import random
from collections import Counter, defaultdict
import re

ASSIGN = r'assign (\w+) = ([^;]+);'
PORT = r'\b(input|output|wire|reg)\s+(?:reg\s+)?(?:\[(\d+):0\]\s+)?(\w+)\s*[,;\n]'
REF = r'\b(?:w|in_|out_)\d+\b'

def unpack(x):
    if re.fullmatch(REF,x):
        return x
    return re.fullmatch(r"\{\d+'b0, (\w+)\}",x)[1]

class Graph:
    def __init__(self,src,split=False):
        # Segment by actual selection statements. Generator comments are not inputs.
        clean=re.sub(r"//[^\n]*|/\*.*?\*/", " ", src, flags=re.S)
        start=re.search(r"\balways\b|\bassign\s+\w+\s*=\s*sel_\d+\s*\?",clean)
        if not start:
            raise ValueError("No supported selection statement in public-format tc module")
        self.head,sel=clean[:start.start()],clean[start.start():]
        ports=re.findall(PORT,self.head)
        w=self.w={n:int(msb or '0')+1 for k,msb,n in ports}
        self.ins=[n for k,b,n in ports if k=='input']
        self.outs=[n for k,b,n in ports if k=='output']
        self.dp=dict(re.findall(ASSIGN,self.head))
        self.ext=set(self.outs)
        for n,expr in re.findall(ASSIGN,self.head):
            self.ext.update(re.findall(REF,expr))
        mux=self.mux={}
        for dest,expr in re.findall(ASSIGN,sel):
            s,a,b=re.fullmatch(r'(sel_\d+) \? (.+) : (.+)',expr).groups()
            assert w[s]==1
            mux[dest]=[(s,unpack(a)),('~'+s,unpack(b))]
        for s,body in re.findall(r'case \((sel_\d+)\)(.*?)endcase',sel,re.S):
            rows=re.findall(r"(\d+'b[01]+|default) : (\w+) = (.+?);",body)
            n=w[s]
            dest=rows[0][1]
            nondef={int(c.split('b')[1],2) for c,d,x in rows if c!='default'}
            missing=set(range(1<<n))-nondef
            assert len(missing)==1 and len(rows)==1<<n and sum(c=='default' for c,d,x in rows)==1
            mux[dest]=[]
            for c,d,x in rows:
                assert d==dest
                k=next(iter(missing)) if c=='default' else int(c.split('b')[1],2)
                mux[d].append((f"({s} == {n}'d{k})",unpack(x)))
        assert len(mux)==sel.count('assign ')+sel.count('endcase')
        self.fan=Counter()
        for d,arms in mux.items():
            for _,son in arms:
                if w[son]>w[d]: self.ext.add(d)
                self.fan[son]+=1
        self.roots=[n for n in mux if n in self.ext or self.fan[n]>1]
        self.retained=set()
        if split:
            # Preserve the top decision, pool separately inside child cones.
            old=set(self.roots)
            self.retained={r for r in old if any(x in mux and x not in old for _,x in mux[r])}
            boundary=old | {x for r in self.retained for _,x in mux[r] if x in mux}
            self.roots=[d for d in mux if d in boundary]
            self.ext.update(x for r in self.retained for _,x in mux[r] if x in self.dp)
        self.paths={}
        for r in self.roots:
            leaves=defaultdict(list)
            def visit(d,conditions):
                if d!=r and (d not in mux or d in self.roots):
                    leaves[d].append(conditions)
                    return
                for pred,son in mux[d]:
                    visit(son,conditions+(pred,))
            visit(r,())
            self.paths[r]=dict(leaves)
        self.uses=Counter(x for leaves in self.paths.values() for x in leaves)
        assert all(x in self.uses for x in self.fan if x not in mux)
def vectors(g,seed,count):
    rnd=random.Random(seed)
    positions={}
    total=0
    for n in reversed(g.ins):
        positions[n]=total
        total+=g.w[n]
    yield 0
    yield (1<<total)-1
    for _ in range(count):
        yield rnd.getrandbits(total)
    # Ensure even the deepest branch of every local selection cone gets exercised.
    for leaves in g.paths.values():
        for paths in leaves.values():
            for path in paths:
                for _ in range(2):
                    v=rnd.getrandbits(total)
                    assigned={}
                    for p in path:
                        n=re.search(r'sel_\d+',p)[0]
                        val=int(p.split("'d")[1][:-1]) if p.startswith('(') else int(not p.startswith('~'))
                        assert n not in assigned or val==assigned[n]
                        assigned[n]=val
                        v=(v & ~(((1<<g.w[n])-1)<<positions[n])) | (val<<positions[n])
                    yield v

