"""Observe one fixture continuously, including while Python is choosing.

Create Stream(page) immediately after the fixture, call read(epoch) in
place of the one-shot observation, and reset() in finally before reuse.
A Playwright error disqualifies the trial. Never retry a missed generation.
"""

from playwright.sync_api import JSHandle, Page

# Private per-case state. No page globals, fixture internals or dispatch.
_OPEN = """() => {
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
    sample();
    return {
        async read(epoch) {
            if (epoch !== cursor || wake) throw new Error("out of sequence");
            sample();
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

    def __init__(self, page: Page):
        self.page = page
        self._handle: JSHandle | None = page.evaluate_handle(_OPEN)

    def read(self, epoch: int) -> dict:
        if self._handle is None:
            raise RuntimeError("observer closed")
        return self.page.evaluate("([watch, epoch]) => watch.read(epoch)", [self._handle, epoch])

    def decide(self, epoch: int, attempted: int):
        """Consume at most one ordered observation beside the fixture gate."""
        if self._handle is None:
            raise RuntimeError("observer closed")
        return self.page.evaluate(
            """async ([watch, epoch, attempted]) => {
                let state;
                try {
                    state = await watch.read(epoch);
                } catch (error) {
                    return [{error: error.message}, "gap"];
                }
                const label = state.instruction;
                if (state.stopped || state.epoch <= attempted || label === "Paused" ||
                    state.labels.filter(v => v === label).length !== 1)
                    return [state, null];
                return [state, window.propose({epoch: state.epoch, label})];
            }""",
            [self._handle, epoch, attempted],
        )

    def reset(self) -> None:
        handle, self._handle = self._handle, None
        if handle is not None:
            try:
                self.page.evaluate("watch => watch.reset()", handle)
            finally:
                handle.dispose()
