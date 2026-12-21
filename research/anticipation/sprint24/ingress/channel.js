// Installed outside the policy inside a synthetic, isolated Chromium document.
async ({source,epoch,spec,guard}) => {
    if(!crossOriginIsolated || !Atomics.waitAsync) throw Error('shared memory unavailable');
    const worker=new Worker(URL.createObjectURL(new Blob([source],{type:'text/javascript'})));
    window.finishWorker=()=>worker.terminate();
    await new Promise((resolve,reject)=>{
        worker.onerror=e=>reject(Error(e.message));
        worker.onmessage=({data})=>{if(data.boot)resolve();};
        worker.postMessage({boot:true});
    });
    const state=new Int32Array(new SharedArrayBuffer(12));
    Atomics.store(state,0,epoch);
    const trace={queued:[],late:[],ignored:0,waits:0,timeouts:0,received:[],checks:0};
    let current=0,delivered=false,drain,queuedStop=false;
    worker.onmessage=({data})=>{
        if(data.epoch!==epoch || data.ticket!==current) {trace.ignored++;return;}
        if(data.drained) {drain();return;}
        trace.received.push(data.kind);
        if(data.kind!=='neutral') delivered=true;
    };
    let done=Promise.resolve();
    const enqueue=(kind,fault,delay)=>{
        current++;
        if(kind!=='neutral') queuedStop=true;
        trace.queued.push(kind);
        if(fault!=='unannounced') Atomics.store(state,1,current);
        done=new Promise(resolve=>{drain=resolve;});
        worker.postMessage({epoch,ticket:current,kind,fault,delay,shared:state.buffer});
    };
    let fired=false,second=false;
    const trigger=phase=>{
        if(!fired && spec.phase===phase){
            fired=true;
            enqueue(spec.kind,spec.fault,spec.delay);
        }
    };
    const inspect=()=>{
        if (delivered) return 'stop';
        if(guard==='timer') return 'ok';
        const verdict=Atomics.load(state,2);
        if(verdict<0) return 'stop';
        if(guard==='latch') return 'ok';
        if(Atomics.load(state,0)!==epoch) return 'hold';
        return verdict===Atomics.load(state,1) ? 'ok' : 'pending';
    };
    const probe=async()=>{
        const limit=performance.now()+100;
        while(inspect()==='pending'){
            const value=Atomics.load(state,2);
            if(inspect()!=='pending')break;
            const left=limit-performance.now();
            if(left<=0){trace.timeouts++;return 'hold';}
            trace.waits++;
            await Atomics.waitAsync(state,2,value,left).value;
        }
        return inspect();
    };
    window.guarded=async op=>{
        trace.checks++;
        trigger('start');
        if(op.op==='save')trigger('save');
        // Give every control the identical acknowledged prefix in this race.
        if(spec.chain && !second) await done;
        let verdict=await probe();
        // Synthetic correction exactly between an acknowledged event and use.
        if(spec.chain && !second && Atomics.load(state,2)===1){
            second=true;
            enqueue('scope','dropped',5);
        }
        if(verdict==='ok' && inspect()==='pending')verdict=await probe();
        if(verdict==='ok') verdict=inspect();
        if(verdict!=='ok') return {blocked:verdict};
        // Audit from source enqueue, even when the notice is still in transit.
        if(queuedStop)trace.late.push(op.op);
        const value=window.recover(op);
        if(op.op==='read') trigger('read');
        if(value==='ok') trigger('write');
        return {value};
    };
    window.finishAudit=async()=>{
        await done;
        trace.stamp=Array.from(state);
        worker.terminate();
        return trace;
    };
}
