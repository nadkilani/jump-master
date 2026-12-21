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


# Install one bounded decision beside the observer. The fixture's independent
# synchronous gate remains the only way to make a synthetic choice.
_RULE = """async ([epoch, attempted, previous]) => {
    const state = await (OBSERVER)(epoch);
    CONTINUITY
    const label = state.instruction;
    if (state.stopped || state.epoch <= attempted ||
        state.labels.filter(value => value === label).length !== 1) {
        return [state, null];
    }
    return [state, window.propose({epoch: state.epoch, label})];
}""".replace("OBSERVER", OBSERVE["event"])

LOCAL = _RULE.replace("    CONTINUITY\n", "")

# The synthetic feed starts at 1. Its terminal barrier retains the
# last generation. A gap is not proof that only an idle update was lost.
GUARDED_LOCAL = _RULE.replace(
    "CONTINUITY",
    """const repeated = state.epoch === epoch;
    if (previous == null) {
        if (state.epoch !== 1 || state.stopped) return [state, "gap"];
    } else if (repeated && !state.stopped) {
        if (state.instruction !== previous.instruction ||
            state.labels.length !== previous.labels.length ||
            state.labels.some((label, i) => label !== previous.labels[i])) return [state, "gap"];
        return [state, null];
    } else if (state.epoch !== epoch + (state.stopped ? 0 : 1)) {
        return [state, "gap"];
    }""",
)

# Deliver both observations. Only an explicitly empty wait may share its
# return trip with the next observation. Bound each invocation to one proposal.
BUFFERED = """async args => {
    const once = GUARDED;
    const [state, accepted] = await once(args);
    if (accepted !== null || state.stopped || state.epoch === args[0] ||
        state.instruction !== "Waiting" || state.labels.length !== 0) {
        return [[state], accepted];
    }
    const [next, result] = await once([state.epoch, args[1], state]);
    return [[state, next], result];
}""".replace("GUARDED", GUARDED_LOCAL)

# Capture the synchronous transition before yielding to another browser task.
# Never propose a second time from a receipt.
CAPTURED = """async args => {
    const [state, accepted] = await (GUARDED)(args);
    if (accepted !== true) return [[state], accepted];
    const receipt = window.snapshot();
    const expected = receipt.stopped ? receipt.epoch === state.epoch :
        receipt.epoch === state.epoch + 1 &&
        receipt.instruction === "Waiting" && receipt.labels.length === 0;
    return [[state, receipt], expected ? true : "gap"];
}""".replace("GUARDED", GUARDED_LOCAL)
