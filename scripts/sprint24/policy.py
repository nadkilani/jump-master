"""Only the observation schedule and proposal policy belong here."""

OBSERVE = {
    "poll": "() => window.snapshot()",
    "event": """epoch => new Promise(resolve => {
        let timer;
        const observer = new MutationObserver(read);
        function read() {
            const state = window.snapshot();
            if (state.stopped || state.epoch !== epoch || timer === null) {
                observer.disconnect();
                clearTimeout(timer);
                resolve(state);
            }
        }
        observer.observe(document.body, {childList: true, subtree: true});
        timer = setTimeout(() => { timer = null; read(); }, 125);
        read();
    })""",
}


def choose(state: dict) -> dict | None:
    name = state["instruction"]
    if state["labels"].count(name) == 1:
        return {"epoch": state["epoch"], "label": name}
    return None
