import json, sys, statistics as st, glob
MULTI={13,15,16,20,115}
def q(v):
    v=sorted(x for x in v if x is not None)
    if not v: return "-"
    if len(v)<2: return f"{v[0]:.2f} (n=1)"
    qs=st.quantiles(v,n=4)
    return f"{st.median(v):.2f} [{qs[0]:.2f}-{qs[2]:.2f}] n={len(v)}"
def first_act(tid,r):
    a=[x[0] for x in r.get("acts",[])]
    if tid in MULTI: a=[t for t in a if t>-1.0]
    return a[0] if a else None
def score_t(tid,r):
    if tid==9: return r.get("end_to_first_audio_s")
    if tid==18: return None
    if tid in (26,27): return r["tools"][0][0] if r.get("tools") else None
    return first_act(tid,r)
files=[f for a in sys.argv[1:] for f in glob.glob(a)]
rows=[json.loads(l) for f in files for l in open(f)]
bad=[r for r in rows if "run error" in r.get("note","") or "quota" in json.dumps(r).lower()]
rows=[r for r in rows if r not in bad]
arms={}
for r in rows: arms.setdefault(r.get("variant","-"),[]).append(r)
print(f"runs {len(rows)} (+{len(bad)} errors/quota)")
for arm in sorted(arms):
    rs=arms[arm]; right=sum(bool(r["passed"]) for r in rs)
    sc=[];tool=[];vadend=[];lat=[];ta=[];hold=0;fails=[];mid=0;fr=[];wh=[];aend=[]
    for r in rs:
        tid=int(r["scenario"])
        sc.append(score_t(tid,r))
        tools=[x for x in r.get("tools",[]) if not (tid in MULTI and x[0]<=-1.0)]
        fa=first_act(tid,r)
        if tools:
            t0=tools[0][0]; tool.append(t0)
            ends=[t for t,k in r.get("vad",[]) if k=="end" and -1.0<t<=t0+0.01]
            if ends: vadend.append(ends[-1]); lat.append(t0-ends[-1])
            if fa is not None and tid not in (26,27): ta.append(fa-t0)
        if any("settled_ms" in e for e in r.get("trace",[])): hold+=1
        if r.get("calls_mid"): mid+=1
        fr.append(r.get("frames_to_model")); wh.append(r.get("frames_withheld"))
        if r.get("aend_to_toolcall_s") is not None: aend.append(r["aend_to_toolcall_s"])
        if not r["passed"]: fails.append(f"{tid}: {r['note'][:150]}")
    print(f"\n== {arm}: right {right}/{len(rs)}; scorecard time (first act) {q(sc)}")
    print(f"   service turn end {q(vadend)}; turn end->tool call {q(lat)}; tool call->act {q(ta)}; tool call {q(tool)}")
    print(f"   first acts held by settle: {hold}; tries with a tool call inside a spoken request: {mid}; frames to model per run {sorted(set(fr))}, withheld {sorted(set(wh))}" + (f"; activityEnd->toolCall {q(aend)}" if aend else ""))
    for f in fails: print("   FAIL", f)
if "-t" in sys.argv[0:0]: pass
