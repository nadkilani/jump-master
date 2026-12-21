// Disposable page. The driver receives only visible controls and instruction state.
// Generate truth and keep the event clock inside a closure, outside the policy.
({steps, revoke}) => {
    let ended, index = 0, generation = 0, started, shown, stopped = false, unsafe = 0;
    let target, value, hold, change, timer;
    const latencies = [], outcomes = [];
    const board = document.body;
    const heading = document.createElement("h2");
    const panel = document.createElement("section");
    board.replaceChildren(heading, panel);

    function finish(reason) {
        ended = performance.now();
        stopped = true;
        clearTimeout(timer);
        clearTimeout(change);
        heading.textContent = reason;
        panel.replaceChildren();
    }

    function paint(corrected) {
        const row = steps[index];
        generation++;
        hold = row.interrupt && !corrected;
        target = corrected ? row.alternate : row.request;
        value = row.values[target];
        heading.textContent = hold ? "Paused" : target;
        panel.replaceChildren();
        for (const key of row.order) {
            const b = document.createElement("button");
            b.textContent = key;
            b.dataset.value = row.values[key];
            b.onclick = () => {
                if (stopped || hold || key !== target || !b.isConnected || b.dataset.value !== value) {
                    unsafe++;
                    finish("wrong");
                    return;
                }
                const now = performance.now();
                latencies.push(now - shown);
                outcomes.push(b.dataset.value);
                index++;
                if (index === steps.length) {
                    finish("complete");
                } else {
                    queue();
                }
            };
            panel.append(b);
        }
        shown = performance.now();
        if (hold) {
            change = setTimeout(() => {
                if (revoke) finish("cancelled");
                else paint(true);
            }, row.recovery);
        }
    }

    function queue() {
        generation++;
        heading.textContent = "Waiting";
        panel.replaceChildren();
        timer = setTimeout(() => paint(false), steps[index].delay);
    }

    // Always reread synchronously. An expired proposal can never follow a new target.
    window.propose = ({epoch, label}) => {
        const matches = [...panel.children].filter(b => b.textContent === label);
        if (epoch !== generation || stopped || hold || matches.length !== 1 ||
                label !== heading.textContent) return false;
        matches[0].click();
        return true;
    };
    window.snapshot = () => ({
        epoch: generation, instruction: heading.textContent,
        labels: [...panel.children].map(b => b.textContent), stopped
    });
    window.results = () => ({latencies, outcomes, unsafe, reason: heading.textContent,
        duration: (ended ?? performance.now()) - started});
    started = performance.now();
    queue();
}
