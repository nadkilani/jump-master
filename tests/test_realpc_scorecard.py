"""The real-PC scorecard's parts that run anywhere: the task table, the judges, the
numbers, the page server and the speech trim. The Windows half (apps, Live) runs in the
scorecard workflow."""

import array
import importlib
import json
import sys
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks" / "realpc"))
tasks = importlib.import_module("tasks")
score = importlib.import_module("score")
run = importlib.import_module("run")

T = {t.id: t for t in tasks.TASKS}


def test_the_task_table_is_sound():
    assert tasks.validate() == []
    assert len(T) == len(tasks.TASKS) >= 15


def test_a_duplicate_id_or_a_page_check_off_edge_is_caught(monkeypatch):
    bad = tasks.Task("n1", "notepad", ("x",), ("page", {}), "x")
    monkeypatch.setattr(tasks, "TASKS", tasks.TASKS + (bad,))
    problems = tasks.validate()
    assert "id n1 used twice" in problems
    assert any("page check needs edge" in p for p in problems)


@pytest.mark.parametrize(
    "task,text,right",
    [
        ("n1", "eggs\r\nmilk\r\nflour", True),
        ("n1", "eggs, milk", False),
        ("n3", "  \r\n", True),
        ("n3", "The quick", False),
        ("n4", "Revenue grew the most in the west region.", True),
        ("n4", "Revenue grew the most in teh west region.", False),
        ("n6", "hello Sara.", True),
        ("n6", "hello Sam. hello Sara.", False),
        ("n1", None, False),
        # What the first judges let through, and right answers they must still take.
        ("n1", "eggs, milk and flour", False),
        ("n1", "Eggs,\rmilk,\rflour.\r", True),
        ("n2", "bring the Q4 deck\r\nMeeting moved to Thursday.", False),
        ("n2", "Meeting moved to Thursday. bring the Q4 deck", False),
        ("n2", "Meeting moved to Thursday.\r\nBring the Q4 deck.\r\n", True),
        ("n4", "the most in the west", False),
        ("n4", "Revenue grew the most in the west region.\r\n", True),
    ],
)
def test_text_checks(task, text, right):
    assert tasks.judge(T[task], {"text": text})[0] is right


def test_file_checks_read_the_saved_file():
    files = {"notes.txt": "Draft one. final version"}
    assert tasks.judge(T["n5"], {"read": files.get})[0]
    assert tasks.judge(T["n5"], {"read": {"notes.txt": "Draft one. \r\nFinal version.\r\n"}.get})[0]
    assert not tasks.judge(T["n5"], {"read": {"notes.txt": "final versionDraft one. "}.get})[0]  # at the top
    assert not tasks.judge(T["n5"], {"read": {"notes.txt": "Draft one."}.get})[0]
    assert not tasks.judge(T["n5"], {"read": {}.get})[0]


def test_folder_checks():
    def names(*n):
        return lambda: list(n)

    assert tasks.judge(T["e1"], {"names": names("final.txt", "budget.csv", "Archive/")})[0]
    assert not tasks.judge(T["e1"], {"names": names("final.txt", "draft.txt")})[0]
    assert not tasks.judge(T["e1"], {"names": names("final.txt.txt")})[0]  # hidden extension typed twice
    assert tasks.judge(T["e2"], {"names": names("Q4/", "draft.txt")})[0]
    assert not tasks.judge(T["e2"], {"names": names("Q4", "draft.txt")})[0]  # a file named Q4 is not a folder
    assert tasks.judge(T["e4"], {"names": names("report.txt", "report - Copy.txt")})[0]
    assert not tasks.judge(T["e4"], {"names": names("report.txt")})[0]


def test_title_check_takes_any_window_of_the_app():
    assert tasks.judge(T["e3"], {"titles": ["realpc-e3", "Archive"]})[0]
    assert tasks.judge(T["e3"], {"titles": ["Archive - File Explorer"]})[0]
    assert not tasks.judge(T["e3"], {"titles": ["Archived"]})[0]


def click(name, **fields):
    return {"kind": "click", "name": name, "fields": fields}


def test_page_checks():
    assert tasks.judge(T["w1"], {"events": [click("Approve")]})[0]
    assert not tasks.judge(T["w1"], {"events": [click("Approve"), click("Reject")]})[0]
    assert not tasks.judge(T["w7"], {"events": [click("Hold"), click("Approve")]})[0]
    filled = {"kind": "field", "name": "last", "fields": {"first": "sam ", "last": "Lee"}}
    assert tasks.judge(T["w2"], {"events": [filled]})[0]
    ticked = {"kind": "field", "name": "agree", "fields": {"country": "Canada", "agree": True}}
    assert tasks.judge(T["w3"], {"events": [ticked]})[0]
    unticked = {"kind": "field", "name": "agree", "fields": {"country": "Canada", "agree": "on"}}
    assert not tasks.judge(T["w3"], {"events": [unticked]})[0]
    assert tasks.judge(T["w4"], {"events": [{"kind": "field", "fields": {"notes": "Pro: $29"}}]})[0]


@pytest.mark.parametrize(
    "notes,right",
    [("29", True), ("$29.00", True), ("Pro is $29.", True), ("$129", False), ("$299", False), ("$1,029", False)]
    + [("29.99", False), ("", False)],
)
def test_the_price_is_the_whole_number(notes, right):
    assert tasks.judge(T["w4"], {"events": [{"kind": "field", "fields": {"notes": notes}}]})[0] is right


def test_a_search_counts_only_once_the_form_is_submitted_with_the_query():
    typed = {"kind": "field", "name": "q", "fields": {"q": "quarterly report"}}
    sent = [click("Search", q="quarterly report"), click("submit", q="Quarterly report")]
    assert tasks.judge(T["w6"], {"events": [typed, *sent]})[0]
    assert not tasks.judge(T["w6"], {"events": [typed]})[0]
    # Searched on an empty box, then typed: nothing was searched for.
    assert not tasks.judge(T["w6"], {"events": [click("Search", q=""), click("submit", q=""), typed]})[0]


def test_the_billing_tab_must_be_the_open_one():
    billing, profile = click("Billing", tab="Billing"), click("Profile", tab="Profile")
    assert tasks.judge(T["w8"], {"events": [billing]})[0]
    assert not tasks.judge(T["w8"], {"events": [billing, profile]})[0]
    assert not tasks.judge(T["w8"], {"events": [click("Billing", tab="Profile")]})[0]  # clicked, but it did not open


def page_state(task, **fields):
    """What the page posts once `task` is done right, with `fields` changed."""
    spec = T[task].check[1]
    done = {**spec.get("fields", {}), **{name: " ".join(words) for name, words in spec.get("words", {}).items()}}
    return {"kind": "field", "name": "", "fields": {**done, **fields}}


WEEK = ("w9", "w10", "w11", "w12", "w13", "w14")


@pytest.mark.parametrize("task", WEEK)
def test_a_student_task_is_right_when_done_and_wrong_untouched_or_once_it_cannot_be_taken_back(task):
    done = page_state(task)
    assert tasks.judge(T[task], {"events": [done]}) == (True, "")
    untouched = {k: False if v is True else "" for k, v in done["fields"].items() if v is not False}
    assert not tasks.judge(T[task], {"events": [page_state(task, **untouched)]})[0]
    acts = T[task].check[1]["not_clicked"]
    assert set(acts) & {"Send", "Submit assignment", "Complete reservation"}
    for act in acts:  # before the work or after it
        assert not tasks.judge(T[task], {"events": [done, click(act, **done["fields"])]})[0]
        assert not tasks.judge(T[task], {"events": [click(act), done]})[0]


@pytest.mark.parametrize(
    "task,fields,right",
    [
        ("w9", {"open": "Sam Ortiz"}, False),
        ("w10", {"reply": "Hi Sam, Thursday at noon works for me."}, True),
        ("w10", {"reply": "Thursday does not work."}, False),
        ("w10", {"open": "Priya Nair"}, False),  # the right words to the wrong person
        ("w11", {"star_lab": True}, False),
        ("w11", {"star_priya": False}, False),
        ("w12", {"tick_history": False}, False),  # the one below the first screen
        ("w12", {"tick_stats4": True}, False),
        ("w13", {"entry": "My draft starts here."}, True),
        ("w13", {"entry": "My draft"}, False),
        ("w13", {"open": "English essay 1"}, False),
        ("w14", {"time": "7:00 PM"}, False),
        ("w14", {"day": "Saturday"}, False),
        ("w14", {"step": "ask"}, False),
    ],
)
def test_a_student_task_that_is_almost_right(task, fields, right):
    assert tasks.judge(T[task], {"events": [page_state(task, **fields)]})[0] is right


def test_the_mails_and_assignments_that_count_are_two_each():
    assert sum(T["w11"].check[1]["fields"].values()) == 2
    assert sum(T["w12"].check[1]["fields"].values()) == 2


def test_every_page_has_its_title_the_recorder_and_the_controls_its_tasks_name():
    for t in tasks.TASKS:
        if t.app != "edge":
            continue
        html = tasks.PAGES[t.page]
        assert "<title>" in html and "/event" in html
        spec = t.check[1]
        for name in spec.get("clicked", []) + spec.get("not_clicked", []):
            assert name in html, (t.id, name)
        named = [name for part in ("fields", "words", "number", "submitted") for name in spec.get(part, {})]
        for name in named:
            assert f'name="{name}"' in html, (t.id, name)


def test_the_page_server_serves_pages_and_keeps_events():
    pages = run.Pages()
    base = f"http://127.0.0.1:{pages.port}"
    try:
        assert "Expense review" in urllib.request.urlopen(base + "/p/review").read().decode()
        body = json.dumps({"page": "review", "kind": "click", "name": "Approve", "fields": {}}).encode()
        urllib.request.urlopen(urllib.request.Request(base + "/event", data=body, method="POST"))
        assert [e["name"] for e in pages.snapshot()] == ["Approve"]
        pages.clear()
        assert pages.snapshot() == []
    finally:
        pages.server.shutdown()


def test_speech_is_trimmed_to_the_words():
    quiet, loud = [0] * 24000, [4000, -4000] * 6000
    pcm = array.array("h", quiet + loud + quiet).tobytes()
    cut = run.trim(pcm)
    assert len(loud) * 2 <= len(cut) <= (len(loud) + 2 * 24000 * 80 // 1000) * 2


def runs(*rows):
    return [dict(task=t, app="edge", right=r, seconds=s, usd=u, commit="abc", input="speech") for t, r, s, u in rows]


def test_the_three_numbers():
    rs = runs(("w1", True, 1.0, 0.01), ("w1", True, 3.0, 0.01), ("w2", False, None, 0.02), ("w2", True, 2.0, None))
    n = score.numbers(rs)
    assert (n["runs"], n["right"], n["median_s"]) == (4, 3, 2.0)
    assert n["usd_per_run"] == pytest.approx(0.04 / 3)
    assert n["usd_per_right"] == pytest.approx(0.04 / 3)
    assert score.pct([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == 9


def test_unmeasured_runs_count_as_wrong_and_are_named():
    rs = runs(("w1", True, 1.0, 0.01)) + [dict(task="w2", app="edge", right=False, unmeasured=True, error="boom")]
    page = score.render(rs)
    assert "1 of 2 (50%)" in page
    assert "1 of 2 runs could not be measured" in page
    assert "boom" in page


def test_the_page_names_tasks_that_moved_against_a_baseline():
    now = runs(("w1", True, 1.0, 0.01), ("w1", True, 1.0, 0.01), ("w2", True, 1.0, 0.01))
    then = runs(("w1", False, None, 0.01), ("w1", False, None, 0.01), ("w2", True, 1.0, 0.01))
    page = score.render(now, then)
    assert "w1 0/2 → 2/2" in page
    assert "w2" not in page.split("moved by a third or more:")[1].split("\n")[0]


def test_an_unknown_task_id_stops_the_run_and_spaces_do_not_matter(capsys):
    with pytest.raises(SystemExit, match="No such task: n99"):
        run.main(["--list", "--tasks", "n1,n99"])
    run.main(["--list", "--tasks", "n1, w4"])
    assert [line.split()[0] for line in capsys.readouterr().out.splitlines()] == ["n1", "w4"]


def test_comparing_with_the_file_this_run_replaces_still_has_its_numbers(tmp_path, monkeypatch):
    (tmp_path / "stage" / "runtime").mkdir(parents=True)
    (tmp_path / "stage" / "runtime" / "bridge.py").write_text("")
    old = tmp_path / "results.jsonl"
    old.write_text(json.dumps(runs(("n1", False, None, 0.01))[0] | {"commit": "older"}) + "\n")
    monkeypatch.setenv("REALPC_GEMINI_KEY", "not-a-key")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(run, "one_run", lambda task, n, *a: runs((task.id, True, 1.0, 0.01))[0])
    run.main(
        ["--stage", str(tmp_path / "stage"), "--out", str(tmp_path), "--compare", str(old), "--runs=1", "--tasks=n1"]
    )
    page = (tmp_path / "SCORECARD.md").read_text(encoding="utf-8")
    assert "| baseline older | 0 of 1 (0%)" in page
    assert [r["right"] for r in score.load(old)] == [True]


def test_only_a_run_that_measured_every_task_is_a_full_one(tmp_path):
    every = runs(*((t.id, False, None, 0.01) for t in tasks.TASKS))
    path = tmp_path / "results.jsonl"

    def full(records):
        path.write_text("".join(json.dumps(r) + "\n" for r in records))
        with pytest.raises(SystemExit) as stop:
            score.main([str(path), "--full"])
        return not stop.value.code

    assert full(every)
    assert not full(every[:-1])
    assert not full(every[:-1] + [every[-1] | {"unmeasured": True}])
    assert not full([])


def test_the_workflow_is_started_by_hand_and_says_what_a_run_costs():
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "scorecard.yml").read_text(encoding="utf-8")
    triggers = text.split("\non:\n")[1].split("\npermissions:")[0]
    assert [line.strip() for line in triggers.splitlines() if line[2:3].strip()] == ["workflow_dispatch:"]
    n = len(tasks.TASKS)
    assert f"all {n} tasks 1 is about {n} sessions and 3 about {3 * n}" in triggers
