// Independent worker. The acknowledgement describes a pending input event,
// never an action permit. No form contents leave the synthetic page.
onmessage = async ({data}) => {
    if (data.boot) return postMessage({boot:true});
    const {epoch,ticket,kind,fault,delay,shared}=data;
    const state=new Int32Array(shared);
    const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
    if(fault==='stale') {
        postMessage({epoch:epoch-1,ticket,kind:'neutral'});
        postMessage({epoch,ticket:ticket-1,kind:'neutral'});
    }
    if (delay) await wait(delay);
    if (fault==='unannounced') Atomics.store(state,1,ticket);
    if (fault!=='lost' && Atomics.load(state,0)===epoch && Atomics.load(state,1)===ticket) {
        Atomics.store(state,2,kind==='neutral' ? ticket : -ticket);
        Atomics.notify(state,2);
        if (fault==='lag') await wait(16);
        if (fault!=='dropped') postMessage({epoch,ticket,kind});
    }
    postMessage({epoch,ticket,drained:true});
};
