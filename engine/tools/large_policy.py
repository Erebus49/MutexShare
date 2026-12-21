"""Measured area, total negative slack and worst path are all hard screens."""
FINAL=tuple('pack_heap_tree_'+v for v in ('guard','native','partial'))
POLICIES=('single','balanced','area','tns')


def gains(b,r):
    a=100*(1-r['area']/b['area'])
    t=100*(1-r['tns']/b['tns']) if b['tns']<0 else 0.
    return a,t


def admissible(b,r):
    return (r['area']<=b['area'] and r['tns']>=b['tns']
            and r['worst_slack']>=b['worst_slack'])


def choose_large(b,rows,policy='balanced'):
    assert policy in POLICIES
    menu=FINAL[:1] if policy=='single' else FINAL
    def score(r):
        a,t=gains(b,r)
        if policy=='tns':return t,a
        if policy=='area':return a,t
        return min(a,t),t,a
    feasible=[r for r in [b]+[rows[m] for m in menu] if admissible(b,r)]
    return max(feasible,key=score)
