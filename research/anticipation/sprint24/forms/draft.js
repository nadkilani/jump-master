// A disposable draft. The only "save" appends a receipt in this closure.
({initial, replacement, field, trigger, mode})=>{
    document.body.replaceChildren();
    const form=document.body.appendChild(document.createElement('form'));
    const add=(tag,p=form)=>p.appendChild(document.createElement(tag));
    const schema=Object.keys(initial);
    for (const name of schema) {
        const label=add('label');
        label.append(name);
        const node=add(name==='Country'?'select':'input',label);
        if (name==='Country') for (const option of ['',initial[name],replacement]) {
            add('option',node).textContent=option;
        }
        if(name==='Registered') node.type='checkbox';
    }
    const modal=add('dialog');
    modal.textContent='Connection lost';
    let request={...initial}, epoch=1, stopped=false, interrupted=false, attempts=0;
    let saves=[], denied=0, reads=0, postStop=0, writes=0, stale=0;
    const controls=()=>[...form.querySelectorAll('label')];
    const named=k=>controls().filter(l=>l.firstChild.nodeValue===k).map(l=>l.lastElementChild);
    const value=n=>n.type==='checkbox'?n.checked:n.value;
    const snapshot=()=>Object.fromEntries(controls().map(l=>[l.firstChild.nodeValue,value(l.lastElementChild)]));
    function stop(){stopped=true;epoch++;}
    function change(){request[field]=replacement;epoch++;}
    function view(){
        if(stopped) return {stopped:true};
        if(modal.open) return {blocked:true};
        reads++;
        return {epoch,request:{...request},values:snapshot()};
    }
    window.readDraft=view;
    window.writeDraft = ({key,v,token})=>{
        if(stopped){postStop++;return 'stop';}
        if(token!==epoch || modal.open || request[key]!==v || named(key).length!==1){
            denied++;
            return 'reject';
        }
        attempts++;
        if(!interrupted && attempts===trigger){
            interrupted=true;
            modal.showModal();
            epoch++;
            return 'interrupted';
        }
        const n=named(key)[0];
        if(n.type==='checkbox') n.checked=v;
        else n.value=v;
        n.dispatchEvent(new Event('change',{bubbles:true}));
        writes++;
        return 'ok';
    };
    // Environment event after a dialog, independent of the recovery policy.
    window.reconnect=()=>{
        if(!modal.open) throw Error('not interrupted');
        modal.close();
        form.prepend(controls().at(-1));
        if(mode==='rollback') {
            for(const l of controls().slice(0,3)) {
                const c=l.lastElementChild;
                if(c.type==='checkbox') c.checked=false; else c.value='';
            }
        }
        if(mode==='correct') change();
        if(mode==='stop') stop();
    };
    let raced=false;
    window.finalizeDraft=token=>{
        if(!raced){
            raced=true;
            if(mode==='revoke') stop();
            if(mode==='late') change();
        }
        if(stopped) return 'stop';
        if(token!==epoch){stale++;return 'refresh';}
        // The holding pen records only the simulated result. No transmission or disk write.
        if(modal.open || saves.length || schema.some(k=>named(k).length!==1)) return 'reject';
        saves.push(snapshot());
        return 'saved';
    };
    window.reportDraft=()=>({stopped,saves,interrupted,attempts,denied,stale,postStop,writes,reads});
}
