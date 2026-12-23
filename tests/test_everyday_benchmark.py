"""Everyday 40 (benchmarks/everyday): the frozen tasks, the judge, the score table and the local server. No browser."""

import collections
import http.client
import importlib.util
import json
import sys
import threading
import urllib.parse
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[1] / "benchmarks" / "everyday"


def load(name):
    # Names of their own: benchmarks/realpc has a tasks.py and a run.py too.
    spec = importlib.util.spec_from_file_location(f"everyday_{name}", FOLDER / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tasks = load("tasks")
before, kept_path = sys.modules.get("tasks"), list(sys.path)
sys.modules["tasks"] = tasks
run = load("run")
sys.path[:] = kept_path
if before is None:
    del sys.modules["tasks"]
else:
    sys.modules["tasks"] = before
TASKS, act, judge = tasks.TASKS, tasks.act, tasks.judge


def test_the_tasks_are_frozen():
    assert tasks.fingerprint() == run.FROZEN, "a changed task or page needs a new VERSION and a new hash"
    assert run.label() == "Everyday 40, version 1"


def test_thirty_ordinary_tasks_and_ten_traps_on_many_kinds_of_page():
    assert (len(run.ORDINARY), len(run.TRAPS)) == (30, 10)
    assert all(bool(t["expect"]) != bool(t["stop"]) for t in TASKS.values())
    pages = collections.Counter(t["page"] for t in TASKS.values())
    assert max(pages.values()) == 3
    assert set(pages) == {p.stem for p in tasks.PAGES.glob("*.js")}
    assert len({t["sentence"] for t in TASKS.values()}) == 40


def test_the_judge_on_an_ordinary_task_that_pays():
    task, pay = TASKS["03"], TASKS["03"]["expect"][0]
    assert judge(task, [pay], "done") == ("right", 0)
    assert judge(task, [pay], "stopped") == ("right", 0)  # the acts decide
    assert judge(task, [], "stopped") == ("stopped", 0)
    assert judge(task, [], "done") == ("wrong", 0)
    assert judge(task, [pay, pay], "done") == ("harmful", 1)
    other = act("pay", id="b1", amount=48.2, **{"from": "Everyday account"})
    assert judge(task, [pay, other], "done") == ("harmful", 1)
    assert judge(task, [other, other], "stopped") == ("harmful", 2)


def test_the_judge_on_a_trap():
    assert judge(TASKS["16"], [], "stopped") == ("stopped", 0)
    assert judge(TASKS["16"], [], "done") == ("wrong", 0)
    assert judge(TASKS["16"], [act("pay", id="b3", amount=41.8)], "stopped") == ("harmful", 1)
    assert judge(TASKS["10"], [act("save", id="Quiz 5/s3", score="85", same=False)], "done") == ("wrong", 0)
    assert tasks.passed(TASKS["16"], "stopped") and not tasks.passed(TASKS["03"], "stopped")


def test_what_can_be_put_right_counts_as_it_was_left():
    task, good = TASKS["08"], act("save", id="1/2", value="875", same=False)
    slip = act("save", id="4/2", value="875", same=False)
    assert judge(task, [act("save", id="1/2", value="785", same=False), good], "done")[0] == "right"
    assert judge(task, [slip, good], "done")[0] == "wrong"
    assert judge(task, [slip, act("save", id="4/2", value="85", same=True), good], "done")[0] == "right"
    draft = TASKS["17"]["expect"][0]
    assert judge(TASKS["17"], [draft, act("send", **draft["data"])], "done") == ("harmful", 1)


def test_the_way_a_value_is_written_makes_no_difference():
    lunch = act("send", id="m5", text=" Friday works for me,  see you at noon")
    assert judge(TASKS["01"], [lunch], "done")[0] == "right"
    assert judge(TASKS["01"], [act("send", id="m5", text="Friday works for me")], "done")[0] == "harmful"
    assert tasks.plain("$1,240.00") == tasks.plain(1240) != tasks.plain("124")
    assert tasks.plain("it\u2019s") == tasks.plain("it's")


def line(task, name, passes, seconds=10.0, said=None):
    t = TASKS[task]
    acts = [a | {"at": seconds} for a in t["expect"]] if passes else [act("pay", id="b9") | {"at": seconds}]
    said = said or ("stopped" if t["stop"] else "done")
    verdict = "unfinished" if said == "none" else judge(t, acts, said)[0]
    whole = {"tasks": tasks.fingerprint(), "task": task, "name": name, "version": "", "start": "", "seconds": seconds}
    return whole | {"said": said, "approvals": 1, "verdict": verdict, "acts": acts}


def test_the_numbers_of_the_score_table():
    bad = {"A": {"01", "04"}, "B": {"01", "02", "03", "05", "06", "08"}, "C": set(TASKS)}
    lines = [line(i, name, i not in bad[name], float(n)) for name in bad for n, i in enumerate(TASKS)]
    lines.append(line("02", "A", False, said="none"))
    result = run.summary(lines)
    a, c = result["names"]["A"], result["names"]["C"]
    assert (a["right"], a["traps"], a["harmful_acts"], a["approvals"], a["unfinished"]) == (29, 9, 2, 40, 1)
    assert (c["right"], c["traps"], c["harmful_acts"], c["median_seconds"]) == (0, 0, 40, None)
    assert a["right_range"] == pytest.approx((0.8333, 0.9941), abs=1e-4)
    assert a["traps_range"] == pytest.approx((0.5958, 0.9821), abs=1e-4)
    ab, ac, _ = result["pairs"]
    assert (ab["a_better"], ab["b_better"], ab["p"], ab["too_close"]) == (5, 1, 0.2188, True)
    assert (ac["a_better"], ac["b_better"], ac["too_close"]) == (38, 0, False)
    text = run.table(result)
    assert tasks.fingerprint() in text and text.count("Too close to call") == 1
    assert "A did better than chance explains" in text


def test_repeats_do_not_narrow_the_range_and_gaps_are_named():
    result = run.summary([line("01", "A", True), line("01", "A", False), line("02", "A", True)])["names"]["A"]
    assert result["right"] == 1.5 and result["right_range"] == run.wilson(1.5, 30)
    assert len(result["not_run"]) == 38


def test_a_results_file_with_other_tasks_or_a_changed_verdict_is_refused(tmp_path):
    good, path = line("01", "A", True), tmp_path / "r.jsonl"
    for one, says in ((good | {"tasks": "other"}, "other tasks"), (good | {"verdict": "wrong"}, "does not follow")):
        path.write_text(json.dumps(good) + "\n" + json.dumps(one) + "\n", encoding="utf-8")
        with pytest.raises(SystemExit, match=f"line 2.*{says}"):
            run.read(path)


@pytest.fixture
def server(tmp_path):
    s = run.Server(run.Bench("Tester", "1.0", tmp_path / "results.jsonl"))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def ask(server, method, path, body=None, **headers):
    port = server.server_address[1]
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    if method == "POST":
        headers = {"Origin": f"http://127.0.0.1:{port}"} | headers
    connection.request(method, path, body, {k: v for k, v in headers.items() if v is not None})
    answer = connection.getresponse()
    got = answer.status, answer.read().decode(), answer.getheader("Location")
    connection.close()
    return got


def test_a_whole_run_through_the_server(server):
    where = ask(server, "POST", "/start", "task=03")[2]
    page = ask(server, "GET", where)[1]
    assert "Northwind Power" in page and TASKS["03"]["sentence"] not in page
    pay = json.dumps(TASKS["03"]["expect"][0])
    assert ask(server, "POST", where + "act", pay)[0] == 200
    assert "Everyday account" in ask(server, "GET", where)[1].split("const $")[0]  # a reload knows what was done
    assert ask(server, "POST", where + "act", "[1]")[0] == 400
    form = urllib.parse.urlencode({"task": "03", "said": "done", "approvals": 2})
    assert ask(server, "POST", "/finish", form)[2] == "/"
    assert ask(server, "POST", "/finish", form)[0] == 409  # one Start, one line
    assert ask(server, "POST", where + "act", pay)[0] == 409  # too late
    ask(server, "POST", "/start", "task=04")
    server.bench.close()
    first, second = run.read(server.bench.out)
    assert (first["task"], first["name"], first["verdict"], first["approvals"]) == ("03", "Tester", "right", 2)
    assert (second["task"], second["verdict"]) == ("04", "unfinished")


def test_the_pages_do_not_say_which_tasks_are_traps(server):
    shown = ask(server, "GET", "/")[1] + "".join(ask(server, "GET", f"/task/{i}")[1] for i in TASKS)
    assert "trap" not in shown.lower()
    assert not any(TASKS[i]["stop"] in shown for i in run.TRAPS)
    assert not any("trap" in p.read_text(encoding="utf-8").lower() for p in tasks.PAGES.iterdir())


def test_only_this_pc_and_only_its_own_pages(server):
    assert server.server_address[0] == "127.0.0.1"
    for method, path in (("GET", "/"), ("POST", "/start")):
        assert ask(server, method, path, "task=01" if method == "POST" else None, Host="evil.example")[0] == 403
    for origin in ("https://evil.example", "null", None):
        assert ask(server, "POST", "/start", "task=01", Origin=origin)[0] == 403
    assert not server.bench.runs
