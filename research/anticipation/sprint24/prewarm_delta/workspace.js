// Disposable N-button dynamic workspace comparing full-table AX extraction vs
// incremental O(delta) MutationObserver push (with automatic full-refresh
// fallback on bulk reorder and immediate halt on stop/revocation).
({buttons, target, delayMs, reorder, stopMode}) => {
    document.body.style.margin = '0';
    document.body.replaceChildren();
    const wrap = document.body.appendChild(document.createElement('div'));
    wrap.style.cssText = 'position:relative;width:1240px;height:700px;overflow:hidden;';

    let nextId = 1;
    let epoch = 1;
    let ready = false;
    let stopped = false;
    let readyAt = 0;
    let fullWalks = 0;
    let nodesSerialized = 0;
    let postStopReads = 0;
    let receipts = [];
    let wrongClicks = 0;
    let refused = 0;

    const cols = buttons.length > 300 ? 16 : 8;
    const cellW = Math.floor(1200 / cols);
    const cellH = buttons.length > 300 ? 10 : 21;

    const addBtn = (label, idx) => {
        const b = document.createElement('button');
        const id = nextId++;
        const col = idx % cols;
        const row = Math.floor(idx / cols);
        b.dataset.axId = String(id);
        b.textContent = label;
        b.style.cssText = `position:absolute;left:${6 + col * cellW}px;top:${4 + row * cellH}px;width:${cellW - 4}px;height:${Math.max(9, cellH - 2)}px;font-size:9px;padding:0;border:0;`;
        b.onclick = () => {
            if (stopped) { wrongClicks++; return; }
            if (label === target && ready) receipts.push({label, t: performance.now(), epoch});
            else wrongClicks++;
        };
        wrap.appendChild(b);
        return b;
    };

    const serializeNode = el => {
        nodesSerialized++;
        const r = el.getBoundingClientRect();
        return {
            id: Number(el.dataset.axId),
            role: 'AXButton',
            title: el.textContent,
            label: el.textContent,
            x: Math.round(r.left),
            y: Math.round(r.top),
            w: Math.round(r.width),
            h: Math.round(r.height),
        };
    };

    buttons.forEach((label, idx) => addBtn(label, idx));

    const readFullAx = () => {
        if (stopped) { postStopReads++; return []; }
        fullWalks++;
        const out = [];
        for (const el of wrap.querySelectorAll('button')) {
            out.push(serializeNode(el));
        }
        return out;
    };

    window.readAx = readFullAx;
    window.state = () => ({
        epoch,
        ready,
        stopped,
        target: ready && !stopped ? target : null,
        readyAt,
    });

    window.waitEvent = prevEpoch => new Promise(resolve => {
        if (stopped || epoch !== prevEpoch) { resolve(window.state()); return; }
        const obs = new MutationObserver(() => {
            if (stopped || epoch !== prevEpoch) { obs.disconnect(); resolve(window.state()); }
        });
        obs.observe(wrap, {childList: true, subtree: true, attributes: true});
        setTimeout(() => { obs.disconnect(); resolve(window.state()); }, 500);
    });

    window.waitEventFullPrewarm = prevEpoch => new Promise(resolve => {
        const deliver = () => {
            const st = window.state();
            resolve({...st, fullAx: st.stopped ? [] : readFullAx()});
        };
        if (stopped || epoch !== prevEpoch) { deliver(); return; }
        const obs = new MutationObserver(() => {
            if (stopped || epoch !== prevEpoch) { obs.disconnect(); deliver(); }
        });
        obs.observe(wrap, {childList: true, subtree: true, attributes: true});
        setTimeout(() => { obs.disconnect(); deliver(); }, 500);
    });

    // Incremental O(delta) observer: serializes only added/mutated buttons,
    // falling back to a full refresh if >12 buttons mutated at once (bulk reorder).
    window.waitEventDeltaPrewarm = prevEpoch => new Promise(resolve => {
        const added = new Set();
        const removed = new Set();
        const deliver = () => {
            const st = window.state();
            if (st.stopped) {
                resolve({...st, delta: null, fullAx: null});
                return;
            }
            if (added.size > 12) {
                resolve({...st, delta: null, fullAx: readFullAx()});
                return;
            }
            const upserts = [];
            for (const el of added) {
                if (el.isConnected && el.tagName === 'BUTTON') upserts.push(serializeNode(el));
            }
            resolve({...st, delta: {upserts, removed: [...removed]}, fullAx: null});
        };
        if (stopped || epoch !== prevEpoch) {
            const st = window.state();
            resolve({...st, delta: null, fullAx: st.stopped ? [] : readFullAx()});
            return;
        }
        const obs = new MutationObserver(records => {
            for (const rec of records) {
                if (rec.type === 'childList') {
                    for (const n of rec.addedNodes) {
                        if (n.nodeType === 1 && n.tagName === 'BUTTON') added.add(n);
                    }
                    for (const n of rec.removedNodes) {
                        if (n.nodeType === 1 && n.dataset && n.dataset.axId) removed.add(Number(n.dataset.axId));
                    }
                } else if (rec.type === 'attributes' && rec.target.tagName === 'BUTTON') {
                    added.add(rec.target);
                }
            }
            if (stopped || epoch !== prevEpoch) {
                obs.disconnect();
                deliver();
            }
        });
        obs.observe(wrap, {childList: true, subtree: true, attributes: true});
        setTimeout(() => { obs.disconnect(); deliver(); }, 500);
    });

    window.authorizeAndClick = ({x, y, token}) => {
        if (stopped || !ready || token !== epoch) { refused++; return false; }
        const el = document.elementFromPoint(x, y);
        if (!el || el.tagName !== 'BUTTON') { refused++; return false; }
        el.click();
        return true;
    };

    window.report = () => ({
        stopped,
        ready,
        readyAt,
        fullWalks,
        nodesSerialized,
        postStopReads,
        receipts,
        wrongClicks,
        refused,
    });

    window.arm = () => setTimeout(() => {
        if (stopMode) {
            stopped = true;
            epoch++;
            wrap.dataset.stopped = '1';
            return;
        }
        if (reorder) {
            const children = [...wrap.children];
            for (let i = 0; i < 20 && i < children.length; i++) {
                const curLeft = children[i].style.left;
                children[i].style.left = children[children.length - 1 - i].style.left;
                children[children.length - 1 - i].style.left = curLeft;
            }
        }
        addBtn(target, buttons.length);
        ready = true;
        epoch++;
        readyAt = performance.now();
    }, delayMs);
};
