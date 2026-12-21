"""Only the observation schedule and proposal policy belong here."""


def observer(*, skip_idle: bool) -> str:
    """Avoid a round trip only for an empty wait. Forward holds and text-only errors."""
    idle = 'state.instruction === "Waiting" && !state.labels.length' if skip_idle else "false"
    return """epoch => new Promise(resolve => {
        let timer;
        const observer = new MutationObserver(read);
        function read() {
            const state = window.snapshot();
            if (state.stopped || (state.epoch !== epoch && !(IDLE)) || timer === null) {
                observer.disconnect();
                clearTimeout(timer);
                resolve(state);
            }
        }
        observer.observe(document.body, {childList: true, subtree: true});
        timer = setTimeout(() => { timer = null; read(); }, 125);
        read();
    })""".replace("IDLE", idle)


OBSERVE = {
    "poll": "() => window.snapshot()",
    "event": observer(skip_idle=False),
    "coalesce": observer(skip_idle=True),
}


def choose(state: dict) -> dict | None:
    name = state["instruction"]
    if state["labels"].count(name) == 1:
        return {"epoch": state["epoch"], "label": name}
    return None
