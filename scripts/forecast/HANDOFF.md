# Windows handoff

Keep production behavior unchanged. The strongest result is that the
useful lifetime of prepared work matters more than a small model gain.
See [results](README.md) and the independent [PDF startup probe](https://github.com/nadkilani/jump-master/pull/340).

1. **Find removable time.** Repeat the five-app synthetic Windows trial
   with monotonic timestamps from first observable event through dispatch,
   queue, fresh read, verification and confirmed response. Record p50/p95,
   focus, failures and idle CPU. The reported 111–179 ms medians need
   11–79 ms plus margin to break 100 ms. Try keeping reusable initialization
   warm during an active watch first. Do not subtract Linux timings.
2. **Shadow the existing wait.** Use a disposable harness parallel to
   `src/freefall/live/agent.py::_wait_for` or #337. On approved synthetic
   windows only, consume anonymous samples from the same scope and request
   generation. Never add a blocking call to the callback. Use Python 3.12+
   and the locally exported JSON from the README.

   ```python
   from pathlib import Path
   from scripts.forecast.predict import Forecast, rank

   model = Forecast(Path(".scratch/forecast/net.json"))
   # Strictly increasing elapsed ms, progress (-1 unknown), busy, warning,
   # observed retry count, unrelated UI activity
   prefix = [(0, 0.1, True, False, 0, False), (90, 0.2, True, False, 0, False)]
   branch, probability = rank(model.predict(prefix))
   ```

   Keep only a local score. Discard the prefix and pending results on hold,
   scope change, correction, cancellation or expiry. Missing inputs or model
   errors leave ordinary waits running. Continue checking failures first,
   require current target identity and independent fresh result evidence,
   and retain every permission gate. A score never authorizes or suppresses
   anything. #311 and #295 can supply observed transitions and replay
   expectations, but terminal labels alone cannot reconstruct these prefixes.
3. **If initialization is scarce**, compare shared warm, ETA, table and
   learned ranking at equal CPU and memory budgets. Collect a calibration
   set before locking a separate test by app and machine. Test stale files,
   misleading progress, mid-verification cancellation and two displays.
   Stop on any scope leak, missed failure, stale acceptance or focus theft.
   If prediction cannot beat the shared worker on verified latency and cost,
   keep the simpler worker. Defer visual training until measured misses
   identify a missing signal.
