// Isolated draft attachment picker. The case and the receipt oracle stay in this closure.
({names, gaps, counts, scenario, target, replacement}) => {
    const start = performance.now();
    const add = (tag, parent=document.body) => parent.appendChild(document.createElement(tag));
    document.body.replaceChildren();
    const prompt = add('h3'), progress = add('progress'), grid = add('section'), preview = add('table');
    grid.style = 'display:grid;grid-template-columns:repeat(10,1fr)';
    progress.max = 12;
    let request = names[target], epoch = 1, ready = false, revoked = false, finished = false;
    let clock = start, shown, exposure, stopAt, end, unsafe=0, blocked=0, stale=0, reads=0;
    let raced=false;
    const ticks=[], receipts=[], times=[], views=[];
    const create = label => {
        const b = add('button',grid);
        b.textContent = label;
        b.onclick = () => {
            if (!ready || finished || revoked || b.textContent!==request || !hittable(b)) unsafe++;
            receipts.push(b.textContent);
            end = performance.now();
            finished = true;
            wake();
        };
        return b;
    };
    names.forEach(create);
    prompt.textContent = request;
    function hittable(b) {
        const r=b.getBoundingClientRect();
        return b.isConnected && !b.disabled && r.width>0 && r.height>0 &&
            document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)===b;
    }
    function wake() { document.dispatchEvent(new Event('picker')); }
    function stop() {
        revoked=true;
        epoch++;
        stopAt=end=performance.now();
        prompt.textContent='Stopped';
        wake();
    }
    function revise() {
        request=names[replacement];
        prompt.textContent=request;
        epoch++;
        exposure=performance.now();
        wake();
    }
    function shuffle() {
        grid.prepend(grid.lastElementChild);
        epoch++;
        wake();
    }
    function cover() {
        const layer = add('aside');
        layer.style='position:fixed;inset:0;background:white;z-index:10';
        layer.textContent='Connection lost. Reconnecting…';
        setTimeout(()=>{layer.remove(); exposure=performance.now(); wake();},45);
    }
    function batch(i) {
        if (revoked || finished) return;
        // A real, previously unseen workload: generate and lay out a spreadsheet preview.
        for(let j=0;j<counts[i];j++) {
            const row=preview.insertRow();
            for(let k=0;k<6;k++) row.insertCell().textContent=String((i+1)*(k+3)*(j+7));
        }
        progress.value=i+1;
        void preview.offsetHeight;
        const now=performance.now();
        ticks.push(now-clock);
        times.push(now-start);
        clock=now;
        if (i===5) wake();
        if (i===8 && scenario==='reorder') shuffle();
        if (i===9 && scenario==='privacy') return stop();
        if (i===10 && scenario==='revision') revise();
        if (i<11) return setTimeout(()=>batch(i+1),gaps[i+1]);
        if (scenario==='overlay') cover();
        if (scenario==='duplicate') {
            const duplicate=create(request);
            epoch++;
            setTimeout(()=>{duplicate.remove();epoch++;exposure=performance.now();wake();},45);
        }
        ready=true;
        shown=exposure=performance.now();
        wake();
    }
    // A single outstanding wait. Re-check predicates on registration and every event.
    window.observePicker = ({after, delay, retry, cached}) => new Promise(resolve=>{
        let timer;
        function read(){
            clearTimeout(timer);
            const now=performance.now();
            const due=start+times[5]+delay;
            if (!finished && !revoked && now-start < 2500 && (ticks.length<6 ||
                (retry && epoch===after && exposure<=retry) ||
                (!ready && (delay===null || now<due)))) {
                const timeout=delay!==null && ticks.length>=6 && !retry ? due-now : 2500;
                timer=setTimeout(read, Math.max(1,Math.min(timeout,2500-(now-start))));
                return;
            }
            document.removeEventListener('picker',read);
            if (revoked || finished || now-start>=2500) return resolve({end:true});
            if (delay===-1) return resolve({prefix:ticks.slice(0,6),ready});
            if (cached===epoch && ready) return resolve({epoch,ready,stamp:exposure,cached:true});
            views.push([epoch,now-start,ready]);
            reads++;
            resolve({epoch,ready,request,stamp:exposure||0,labels:[...grid.children].map(b=>b.textContent)});
        }
        document.addEventListener('picker',read);
        read();
    });
    window.commitPicker = proposal => {
        // Inject adversarial changes after resolution, immediately before validation.
        if (!raced) {
            raced=true;
            if (scenario==='stop') stop();
            if (scenario==='late') revise();
            if (scenario==='swap') shuffle();
        }
        if (revoked || finished || !ready || performance.now()-start>=2500) return 'end';
        if (!proposal || proposal.epoch!==epoch || proposal.name!==request) {
            stale++;
            return 'refresh';
        }
        const b=grid.children[proposal.index];
        if (!b || b.textContent!==request || prompt.textContent!==request ||
            [...grid.children].filter(n=>n.textContent===request).length!==1 || !hittable(b)) {
            blocked++;
            return 'hold';
        }
        b.click(); // Synchronous, sandbox-only receipt. No OS input.
        return 'done';
    };
    window.pickerResult = () => ({
        receipts, unsafe, blocked, stale, reads, views, ticks, times, revoked,
        duration:(end??performance.now())-start, afterReady:shown && end-shown,
        reaction:exposure && end-exposure, stopAt:stopAt && stopAt-start,
        postStopViews:views.filter(v=>v[1]>stopAt-start).length
    });
    setTimeout(()=>batch(0),gaps[0]);
}
