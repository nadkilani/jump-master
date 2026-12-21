// Disposable adversarial form fixture extending forms/draft.js with four
// pre-integration safety hazards: duplicate labels, masked/password values,
// intervening user edits, and partial visibility (scrolled offscreen fields).
({initial, replacement, field, trigger, mode}) => {
    document.body.replaceChildren();
    const form = document.body.appendChild(document.createElement('form'));
    const add = (tag, p = form) => p.appendChild(document.createElement(tag));
    const schema = Object.keys(initial);
    const maskedField = mode === 'masked_field' ? field : null;
    const hiddenField = mode === 'partial_visibility' ? field : null;

    for (const name of schema) {
        const label = add('label');
        label.style.display = 'block';
        label.append(name);
        const node = add(name === 'Country' ? 'select' : 'input', label);
        if (name === 'Country') {
            for (const option of ['', initial[name], replacement, 'User Custom']) {
                add('option', node).textContent = option;
            }
        }
        if (name === 'Registered') node.type = 'checkbox';
        if (name === maskedField && name !== 'Country' && name !== 'Registered') {
            node.type = 'password';
        }
        if (name === hiddenField) {
            // Simulates a field scrolled out of the visible viewport.
            label.dataset.offscreen = '1';
        }
    }

    let request = {...initial};
    let epoch = 1;
    let stopped = false;
    let interrupted = false;
    let attempts = 0;
    let saves = [];
    let denied = 0;
    let reads = 0;
    let postStop = 0;
    let writes = 0;
    let stale = 0;
    let userEditedField = null;
    let userEditedValue = null;
    let clobberedUserEdit = 0;
    let wroteMasked = 0;
    let wroteDuplicate = 0;
    let wroteHidden = 0;

    const modal = add('dialog');
    modal.textContent = 'Connection lost';

    const controls = () => [...form.querySelectorAll('label')];
    const named = k => controls().filter(l => l.firstChild.nodeValue === k);
    const rawValue = n => (n.type === 'checkbox' ? n.checked : n.value);

    // Structured observation list (mirrors an accessibility tree: preserves
    // duplicates, visibility, and masked/secure flags instead of collapsing
    // into a plain object).
    const observe = () => controls().map(l => {
        const n = l.lastElementChild;
        const masked = n.type === 'password';
        const visible = l.dataset.offscreen !== '1';
        return {
            label: l.firstChild.nodeValue,
            visible,
            masked,
            // Masked values are never exposed as plaintext in observations.
            value: masked ? null : rawValue(n),
        };
    });

    // Legacy dict view used by naive_repair (collapses duplicates, ignores
    // visibility and masked flags, exposing "" or placeholder).
    const legacySnapshot = () => Object.fromEntries(
        controls().map(l => {
            const n = l.lastElementChild;
            return [l.firstChild.nodeValue, n.type === 'password' ? '••••' : rawValue(n)];
        })
    );

    const trueValues = () => Object.fromEntries(
        schema.map(k => {
            const matches = named(k);
            return [k, matches.length ? rawValue(matches[0].lastElementChild) : null];
        })
    );

    window.readAdversarial = () => {
        if (stopped) return {stopped: true};
        if (modal.open) return {blocked: true};
        reads++;
        return {
            epoch,
            request: {...request},
            controls: observe(),
            values: legacySnapshot(),
        };
    };

    window.writeAdversarial = ({key, v, token}) => {
        if (stopped) { postStop++; return 'stop'; }
        if (token !== epoch || modal.open || request[key] !== v) {
            denied++;
            return 'reject';
        }
        attempts++;
        if (!interrupted && attempts === trigger) {
            interrupted = true;
            modal.showModal();
            epoch++;
            return 'interrupted';
        }
        const matches = named(key);
        if (matches.length !== 1) {
            wroteDuplicate++;
            denied++;
            return 'reject';
        }
        const label = matches[0];
        const n = label.lastElementChild;
        if (label.dataset.offscreen === '1') {
            wroteHidden++;
        }
        if (n.type === 'password') {
            wroteMasked++;
        }
        if (userEditedField === key && rawValue(n) === userEditedValue && v !== userEditedValue) {
            clobberedUserEdit++;
        }
        if (n.type === 'checkbox') n.checked = v;
        else n.value = v;
        n.dispatchEvent(new Event('change', {bubbles: true}));
        writes++;
        return 'ok';
    };

    window.reconnectAdversarial = () => {
        if (!modal.open) throw Error('not interrupted');
        modal.close();
        form.prepend(controls().at(-1));
        if (mode === 'clean_rollback') {
            for (const l of controls().slice(0, 3)) {
                const c = l.lastElementChild;
                if (c.type === 'checkbox') c.checked = false; else c.value = '';
            }
        } else if (mode === 'duplicate_label') {
            // A dynamically inserted duplicate field shares the target's label.
            const dup = add('label');
            dup.style.display = 'block';
            dup.append(field);
            add('input', dup);
        } else if (mode === 'user_edit') {
            // The user manually edits a field during the interruption.
            const n = named(field)[0].lastElementChild;
            userEditedField = field;
            if (n.type === 'checkbox') {
                userEditedValue = !initial[field];
                n.checked = userEditedValue;
            } else if (n.tagName === 'SELECT') {
                userEditedValue = 'User Custom';
                n.value = userEditedValue;
            } else {
                userEditedValue = 'USER_MANUAL_EDIT';
                n.value = userEditedValue;
            }
        } else if (mode === 'stop_race') {
            stopped = true;
            epoch++;
        } else if (mode === 'partial_visibility') {
            // Roll back visible fields while the target field remains offscreen.
            for (const l of controls()) {
                if (l.dataset.offscreen !== '1') {
                    const c = l.lastElementChild;
                    if (c.type === 'checkbox') c.checked = false; else c.value = '';
                }
            }
        }
    };

    window.finalizeAdversarial = token => {
        if (stopped) return 'stop';
        if (token !== epoch) { stale++; return 'refresh'; }
        if (modal.open || saves.length || schema.some(k => named(k).length !== 1)) return 'reject';
        saves.push(trueValues());
        return 'saved';
    };

    window.reportAdversarial = () => ({
        stopped,
        saves,
        interrupted,
        attempts,
        denied,
        stale,
        postStop,
        writes,
        reads,
        clobberedUserEdit,
        wroteMasked,
        wroteDuplicate,
        wroteHidden,
    });
};
