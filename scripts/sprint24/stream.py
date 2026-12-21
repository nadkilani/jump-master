"""Observe one fixture continuously, including while Python is choosing.

Attach immediately after setup, or before a new isolated fixture starts.
Call read(epoch) instead of the one-shot observation. Call reset() in
finally before reuse.
A Playwright error disqualifies the trial. Never retry a missed generation.
"""

from playwright.sync_api import JSHandle, Page

# Private per-case state. No page globals, fixture internals or dispatch.
_OPEN = """beforeStart => {
    const fifo = [];
    let last, failure, wake, cursor = -1;
    const observer = new MutationObserver(sample);

    function fail(message) {
        failure = new Error(message);
        fifo.length = 0;
        observer.disconnect();
        wake?.();
    }

    function sample() {
        if (failure || last?.stopped) return;
        try {
            const {epoch, instruction, labels, stopped} = window.snapshot();
            // queue() and paint() advance once each. finish() does not.
            // Never infer a missing epoch was merely an empty wait.
            if (!last) {
                if (epoch !== 1 || instruction !== "Waiting" || labels.length || stopped)
                    return fail("missed initial wait");
            } else if (!stopped && epoch === last.epoch) {
                if (instruction !== last.instruction || labels.length !== last.labels.length ||
                    labels.some((v, i) => v !== last.labels[i]))
                    fail("changed without a generation");
                return;
            } else if (epoch !== last.epoch + (stopped ? 0 : 1)) {
                return fail("missed generation");
            }
            if (fifo.length >= 32) return fail("observer overflow");
            last = {epoch, instruction, labels: [...labels], stopped};
            fifo.push(last);
            if (stopped) observer.disconnect();
            wake?.();
        } catch {
            fail("snapshot unavailable");
        }
    }

    observer.observe(document.body, {childList: true, subtree: true, characterData: true});
    if (!beforeStart) sample();
    return {
        async read(epoch, immediate = false) {
            if (epoch !== cursor || wake) throw new Error("out of sequence");
            // An early subscription must witness the new scope's first mutation.
            // Do not poll a prior fixture when no start has been observed.
            if (beforeStart && !last && !failure) fail("start not witnessed");
            sample();
            if (immediate && !fifo.length && !failure) fail("missing synchronous receipt");
            if (!fifo.length && !failure && !last.stopped) {
                await new Promise(resolve => {
                    const timer = setTimeout(() => { sample(); wake?.(); }, 125);
                    wake = () => { clearTimeout(timer); wake = null; resolve(); };
                });
            }
            if (failure) throw failure;
            if (!fifo.length && last.stopped) throw new Error("terminal already delivered");
            const state = fifo.shift() ?? last; // watchdog can repeat an unchanged observation
            // Preserve text-only errors, idle and pause evidence. Never
            // deliver a superseded choice board for Python to act on.
            if (fifo.length && state.labels.length && state.instruction !== "Paused") {
                fail("superseded board");
                throw failure;
            }
            cursor = state.epoch;
            return state;
        },
        reset() { fail("observer closed"); }
    };
}"""


class Stream:
    """One reader per fixture. Epochs can repeat across different fixtures."""

    def __init__(self, page: Page, *, before_start: bool = False):
        self.page = page
        self._handle: JSHandle | None = page.evaluate_handle(_OPEN, before_start)

    def read(self, epoch: int) -> dict:
        if self._handle is None:
            raise RuntimeError("observer closed")
        return self.page.evaluate("([watch, epoch]) => watch.read(epoch)", [self._handle, epoch])

    def decide(self, epoch: int, attempted: int):
        """Consume at most one ordered observation beside the fixture gate."""
        states, accepted = self.exchange(epoch, attempted, capture=False)
        return states[0], accepted

    def exchange(self, epoch: int, attempted: int, *, capture: bool):
        """An accepted proposal can return its immediate FIFO receipt in the same call."""
        if self._handle is None:
            raise RuntimeError("observer closed")
        return self.page.evaluate(
            """async ([watch, epoch, attempted, capture]) => {
                let state;
                try {
                    state = await watch.read(epoch);
                } catch (error) {
                    return [[{error: error.message}], "gap"];
                }
                const label = state.instruction;
                if (state.stopped || state.epoch <= attempted || label === "Paused" ||
                    state.labels.filter(v => v === label).length !== 1)
                    return [[state], null];
                const accepted = window.propose({epoch: state.epoch, label});
                if (!capture || accepted !== true) return [[state], accepted];
                // read samples and advances the same cursor before yielding.
                // A later unrelated transition cannot stand in for a receipt.
                let receipt;
                try {
                    receipt = await watch.read(state.epoch, true);
                } catch (error) {
                    return [[state, {error: error.message}], "gap"];
                }
                const expected = !receipt.labels.length && (receipt.stopped
                    ? receipt.epoch === state.epoch
                    : receipt.epoch === state.epoch + 1 && receipt.instruction === "Waiting");
                return [[state, receipt], expected ? true : "gap"];
            }""",
            [self._handle, epoch, attempted, capture],
        )

    def reset(self) -> None:
        handle, self._handle = self._handle, None
        if handle is not None:
            try:
                self.page.evaluate("watch => watch.reset()", handle)
            finally:
                handle.dispose()
