import json,sys,statistics as st,glob,collections
def q(v):
    v=sorted(v); n=len(v)
    if not n: return "-"
    import math
    def p(f):
        k=(n-1)*f; a=math.floor(k); b=math.ceil(k); return v[a]+(v[b]-v[a])*(k-a)
    return f"{p(.5):.2f} [{p(.25):.2f}-{p(.75):.2f}] n={n} min {v[0]:.2f} max {v[-1]:.2f}"
by=collections.defaultdict(list); right=collections.Counter(); tot=collections.Counter(); bytask=collections.defaultdict(list); bad=[]
for f in sys.argv[1:]:
    for l in open(f):
        r=json.loads(l)
        txt=json.dumps(r)
        if 'quota' in txt.lower(): bad.append(f); continue
        a=r.get('variant'); tot[a]+=1; right[a]+=bool(r['passed'])
        v=r.get('aend_to_toolcall_s')
        if v is not None: by[a].append(v); bytask[(a,r.get('task'))].append(v)
for a in tot:
    print(f"{a:45s} right {right[a]}/{tot[a]}  aend->toolCall {q(by[a])}")
for k in sorted(bytask, key=str): print('   ',k, q(bytask[k]))
print('quota lines', bad)
