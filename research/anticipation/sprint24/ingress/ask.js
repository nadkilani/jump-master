// A check is a read barrier only. It can never replace the fixture verifier.
let step=0;
async function checkWorker(op) {
    const channel=new MessageChannel();
    const tag=JSON.stringify([epoch,++step,op.op,op.key??null,op.version??null]);
    return new Promise(resolve=>{
        const finish=answer=>{
            clearTimeout(timer);
            channel.port1.close();
            resolve(answer);
        };
        const timer=setTimeout(()=>{trace.timeouts++;finish(false);},100);
        channel.port1.onmessage=({data})=>{
            if(data!==tag){trace.ignored++;return;}
            finish(true);
        };
        worker.postMessage({check:true,tag,port:channel.port2,fault:spec.fault},[channel.port2]);
    });
}
