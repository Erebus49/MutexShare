"""V4 uses four physical routes, with the V3 result reconstructed inside the run."""
GUARD='pack_heap_tree_guard'
NATIVE='pack_heap_tree_native'
FINAL=(GUARD,NATIVE,'flex')

def gains(b,r):
    a=100*(1-r['area']/b['area'])
    t=100*(1-r['tns']/b['tns']) if b['tns']<0 else 0.
    return a,t

def admissible(ref,r):
    return (r['area']<=ref['area'] and r['tns']>=ref['tns']
            and r['worst_slack']>=ref['worst_slack'])

def choose(rows, constrained):
    """Returns the V3 choice and the actual result. No file or saved score is consulted."""
    base=rows['base']
    alt=rows['flex']
    # When partial_reduce generates no operations, the third V3 candidate is
    # the same as native, including tie order. Only this slot may be replaced.
    pool=[base,rows[GUARD],rows[NATIVE]]
    assert alt['route'] in ('partial','duplicate','compact_guard','compact_demand','demand')
    if alt['route']=='partial':
        pool.append(alt)
    if not constrained:
        v3=min(pool,key=lambda r:r['area'])
        return v3, alt if alt['area']<v3['area'] else v3
    def score(r):
        a,t=gains(base,r)
        return min(a,t),t,a
    v3=max((r for r in pool if admissible(base,r)),key=score)
    # No absolute degradation compared with the former winner, even in WNS.
    if admissible(v3,alt) and (alt['area']<v3['area'] or alt['tns']>v3['tns']):
        return v3,alt
    return v3,v3
