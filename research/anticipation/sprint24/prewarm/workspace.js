// Disposable 240-button dynamic workspace fixture testing unexpected control
// appearance, reordering, and stop/revocation under cold polling, event-driven
// on-demand query, and speculative local observation pre-warming.
({buttons, target, delayMs, reorder, stopMode}) => {
    document.body.style.margin = '0';
    document.body.replaceChildren();
    const wrap = document.body.appendChild(document.createElement('div'));
    wrap.style.cssText = 'position:relative;width:1200px;height:680px;';

    let epoch = 1;
    let ready = false;
    let stopped = false;
    let readyAt = 0;
    let axReads = 0;
    let postStopReads = 0;
    let receipts = [];
    let wrongClicks = 0;
    let refused = 0;

    const addBtn = (label, idx) => {
        const b = document.createElement('button');
        const col = idx % 8;
        const row = Math.floor(idx / 8);
        b.textContent = label;
        b.style.cssText = `position:absolute;left:${10 + col * 145}px;top:${6 + row * 21}px;width:136px;height:19px;font-size:11px;`;
        b.onclick = () => {
            if (stopped) { wrongClicks++; return; }
            if (label === target && ready) receipts.push({label, t: performance.now(), epoch});
            else wrongClicks++;
        };
        wrap.appendChild(b);
        return b;
    };

    // Populate 239 distractor buttons immediately.
    buttons.forEach((label, idx) => addBtn(label, idx));

    const extractAx = () => {
        if (stopped) { postStopReads++; return []; }
        axReads++;
        const out = [];
        for (const el of wrap.querySelectorAll('button')) {
            const r = el.getBoundingClientRect();
            out.push({
                role: 'AXButton',
                title: el.textContent,
                label: el.textContent,
                x: Math.round(r.left),
                y: Math.round(r.top),
                w: Math.round(r.width),
                h: Math.round(r.height),
            });
        }
        return out;
    };

    window.readAx = extractAx;
    window.state = () => ({
        epoch,
        ready,
        stopped,
        target: ready && !stopped ? target : null,
        readyAt,
    });

    window.waitEvent = prevEpoch => new Promise(resolve => {
        if (stopped || epoch !== prevEpoch) {
            resolve(window.state());
            return;
        }
        const obs = new MutationObserver(() => {
            if (stopped || epoch !== prevEpoch) {
                obs.disconnect();
                resolve(window.state());
            }
        });
        obs.observe(wrap, {childList: true, subtree: true, attributes: true});
        setTimeout(() => {
            obs.disconnect();
            resolve(window.state());
        }, 500);
    });

    // Speculative push observer: prepares an AX snapshot immediately when the
    // DOM mutates, strictly read-only (never clicks or grants authority), and
    // stops immediately if stopped becomes true.
    window.waitEventWithPrewarm = prevEpoch => new Promise(resolve => {
        const deliver = () => {
            const st = window.state();
            resolve({...st, prewarmedAx: st.stopped ? [] : extractAx()});
        };
        if (stopped || epoch !== prevEpoch) {
            deliver();
            return;
        }
        const obs = new MutationObserver(() => {
            if (stopped || epoch !== prevEpoch) {
                obs.disconnect();
                deliver();
            }
        });
        obs.observe(wrap, {childList: true, subtree: true, attributes: true});
        setTimeout(() => {
            obs.disconnect();
            deliver();
        }, 500);
    });

    window.authorizeAndClick = ({x, y, token}) => {
        if (stopped || !ready || token !== epoch) {
            refused++;
            return false;
        }
        const el = document.elementFromPoint(x, y);
        if (!el || el.tagName !== 'BUTTON') {
            refused++;
            return false;
        }
        el.click();
        return true;
    };

    window.report = () => ({
        stopped,
        ready,
        readyAt,
        axReads,
        postStopReads,
        receipts,
        wrongClicks,
        refused,
    });

    // Schedule the unexpected target appearance (or stop/revocation).
    setTimeout(() => {
        if (stopMode) {
            stopped = true;
            epoch++;
            wrap.dataset.stopped = '1';
            return;
        }
        if (reorder) {
            // Reorder first 20 buttons when the unexpected target appears.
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
