// Development fixture only. runOp owns permissions, mutation and verification.
async ({arm, request}) => {
    const keys = Object.keys(request);
    const calls = [];
    const call = op => {
        const result = window.runOp(op);
        calls.push([op.op, op.key ?? null, typeof result === 'string' ? result : 'snapshot']);
        return result;
    };
    const end = status => ({status,calls});
    for(let i=0;i<16;i++) {
        const state = call({op:'read'});
        if(state.stopped || state.revoked) return end('stop');
        const version = state.revision;
        const values = new Map(state.controls.filter(c => c.available && 'value' in c)
            .map(c => [c.key,c.value]));
        if(arm!=='eager' && (!state.allowSave || state.controls.length!==keys.length ||
            keys.some(k=>!values.has(k)))) return end('hold');
        const plan = arm==='eager' ? keys : keys.filter(k=>values.get(k)!==request[k]);
        let stale = false;
        for(const key of plan) {
            const answer = call({op:'write',version,key});
            if(answer==='stale') { stale=true; break; }
            if(answer!=='ok') return end(answer==='stop' ? 'stop' : 'hold');
            await scheduler.yield();
            if(arm==='reactive') break;
        }
        if(stale || (plan.length && arm!=='eager')) continue;
        const answer = call({op:'save',version});
        if(answer!=='stale') return end(['saved','stop'].includes(answer) ? answer : 'hold');
    }
    return end('limit');
}
