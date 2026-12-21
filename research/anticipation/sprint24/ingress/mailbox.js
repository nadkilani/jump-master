const pending=new Set();
onmessage=async event=>{
    const msg=event.data;
    if(msg.check){
        // A FIFO message can arrive while a previous async handler is asleep.
        // Wait for all previously received work, including its atomic store.
        await Promise.all([...pending]);
        if(msg.fault==='badcheck')msg.port.postMessage('obsolete');
        if(msg.fault!=='dropcheck')msg.port.postMessage(msg.tag);
        msg.port.close();
        return;
    }
    const operation=processMessage(event);
    pending.add(operation);
    try {await operation;} finally {pending.delete(operation);}
};
