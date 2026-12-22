"""Check exact old/new directed stimuli, including an input with all // lines removed."""
from scan import ROOT,E,V4
import re,importlib.util,sys
def parser(location):
    spec=importlib.util.spec_from_file_location('stim',location)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m
old=parser(V4/'experiments/vectors_v3.py')
new=parser(E/'tests/vectors.py')
def signature(g):
    return g.ins,g.outs,g.w,g.paths
total=0
for j in range(1,5001):
    name=f'case_{j:04d}'
    s=(E/'cases/case'/name/'tc.v').read_text()
    a=old.Graph(s)
    b=new.Graph(s)
    c=new.Graph(re.sub(r'(?m)^\s*//.*$', '',s))
    assert signature(a)==signature(b)==signature(c),name
    def samples(mod,g):
        return list(dict.fromkeys([*mod.vectors(g,name,64),*mod.vectors(g,name,512)]))
    orig=samples(old,a)
    assert orig==samples(new,c),name
    total+=len(orig)
    if j%500==0:print(j,total,flush=True)
assert total==2992064
print('PASS',j,'designs with and without comments,',total,'identical stimuli')
