// One worker per synthetic episode. Publish only consecutive resolved events.
// A negative verdict is permanent within this epoch, even on out-of-order delivery.
const finished=new Set();
let prefix=0;
onmessage=async({data})=>{
    if(data.boot)return postMessage({boot:true});
    const {epoch,ticket,kind,fault,delay,shared}=data;
    const state=new Int32Array(shared);
    if(delay)await new Promise(resolve=>setTimeout(resolve,delay));
    if(fault==='unannounced')Atomics.store(state,1,ticket);
    if(fault!=='lost' && Atomics.load(state,0)===epoch) {
        if(Atomics.load(state,2)>=0) {
            if(kind!=='neutral') Atomics.store(state,2,-ticket);
            else {
                finished.add(ticket);
                while(finished.delete(prefix+1))prefix++;
                Atomics.store(state,2,prefix);
            }
            Atomics.notify(state,2);
        }
        if(fault!=='dropped')postMessage({epoch,ticket,kind});
    }
    postMessage({epoch,ticket,drained:true});
};
