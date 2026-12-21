"""Regenerate parameters, check all held-out jobs, then time warm forecast updates."""
import json
from pathlib import Path
import sys
from time import perf_counter_ns

from forecast import estimate, filtered, generate, np, TRAIN, TEST
from stream import Forecast, parameters


def check():
    prior, rate, noise = estimate(generate(TRAIN, 8000, 7110)[0])
    params = [prior.tolist(), float(rate), float(noise)]
    if "--export" in sys.argv:
        Path(__file__).with_name("params.json").write_text(json.dumps(params,indent=2)+"\n")
    np.testing.assert_allclose(parameters()[0],params[0],atol=1e-12,rtol=0)
    np.testing.assert_allclose(parameters()[1:],params[1:],atol=1e-12,rtol=0)
    params = parameters()
    x = generate(TEST,4000,8230)[0]
    token = object()
    flags = (1,0,-1)
    for bad in [(object(),5,True,flags), (token,6,True,flags), (token,4,True,flags),
                (token,5,False,flags), (token,5,None,flags), (token,5,True,(True,1,0)),
                (token,5,True,(0,)), (token,5,True,(0,0,2))]:
        f = Forecast(token,6,params)
        for i in range(5):
            assert f.update(token,i,True,flags) is None
        assert f.update(*bad) is None and f._post is None
        assert f.update(token,5,True,flags) is None and f._token is None
    actual, times = [], []
    for job in x.tolist():
        f = Forecast(token,100,params)
        for i, values in enumerate(job):
            tick = tuple(values)
            start = perf_counter_ns()
            p = f.update(token,i,True,tick)
            times.append(perf_counter_ns()-start)
            assert (p is None) == (i < 5)
        actual.append(p)
        assert f.update(token,6,True,flags) is None and f._post is None
    np.testing.assert_allclose(actual,filtered(x,(prior,rate,noise)),rtol=0,atol=1e-12)
    print("Matched",len(actual),"jobs. Update microseconds p50/p95/p99:",
          np.round(np.percentile(times,[50,95,99])/1000,3))


if __name__ == "__main__":
    check()
