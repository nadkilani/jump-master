"""A clarifying question keeps the task open (issue 8): pc/freefall_pc/features/question.py,
end to end through bridge.py with the fake model and the fake native client."""
import asyncio

import pytest

from freefall_pc import events
from freefall_pc.context import TaskContext
from freefall_pc.features import question

ASK = 'say "What should the email say?"\n'
# After the question the fake model gets a new script: the follow-up types and finishes.
FOLLOW = '''from freefall.providers import fake
from freefall_pc import hooks

@hooks.on_brain_message("say")
def next_script(ctx, event):
    if event["data"]["text"].endswith("?"):
        fake.SCRIPTS["demo"] = [{follow!r}]
'''


def follow_feature(tmp_path, script='type "Lunch at noon"\ndone "Drafted"\n'):
    path = tmp_path / "follow.py"
    path.write_text(FOLLOW.format(follow=script), encoding="utf-8")
    return path


def test_an_answer_continues_the_same_task(bridge, tmp_path):
    w = bridge.start(task="Draft an email to Sam", scripts={"demo": ASK}, features=[follow_feature(tmp_path)])
    asked = w.wait_kind("question")
    assert asked["text"] == "What should the email say?"
    assert asked["task"] == "Draft an email to Sam" and asked["seconds"] is None  # no answer timer
    assert len(asked["id"]) == 48
    # Waiting: no summary, no done, nothing typed yet.
    assert "summary" not in w.kinds() and "done" not in w.kinds()
    w.send("answer", id="wrong", text="Ignored")       # unknown token: ignored
    w.send("answer", id=asked["id"], text="  ")        # empty: ignored
    w.send("answer", id=asked["id"], text="Lunch at noon")
    w.send("answer", id=asked["id"], text="Again")     # used once
    assert w.finish() == 0
    assert w.kinds()[-1] == "done"
    assert [e for e in w.events if e["kind"] == "question_end"] == [
        {"kind": "question_end", "text": "", "id": asked["id"], "answered": True}]
    # One session, one client: the answer went to the same brain as text, and
    # the follow-up ran in the same mode, then ended the client normally.
    titles = []
    for m in w.trace("to_client", "task.updated"):
        if m["data"]["title"] not in titles:
            titles.append(m["data"]["title"])
    follow = titles
    assert follow[0] == "Draft an email to Sam" and len(follow) == 2
    assert "My answer: Lunch at noon" in follow[1] and "not approval" in follow[1] and "Again" not in follow[1]
    assert w.commands()[-2:] == ['type "Lunch at noon"', 'done "Drafted"']
    assert w.texts("summary") == ["Drafted"]
    assert w.ended()["outcome"] == "done"
    # The client never saw the original task finish before the follow-up did.
    states = [(m["data"]["task_id"], m["data"]["state"]) for m in w.trace("to_client", "task.updated")]
    first = states[0][0]
    assert [s for t, s in states if t == first][-1] == "done"
    assert [s for t, s in states if t == first][:-1] == ["active"] * (len([1 for t, _ in states if t == first]) - 1)


def test_a_question_waits_until_the_tasks_own_time_limit(bridge, tmp_path):
    # No answer timer of its own (the original has none): the task's time limit ends the wait.
    patch = tmp_path / "short.py"
    patch.write_text("from freefall_pc.features import time_limit as t\nt.DEFAULT_S, t.WARN_S, t.GRACE_S = 3, 1, 1\n",
                     encoding="utf-8")
    w = bridge.start(task="Draft an email", scripts={"demo": ASK}, features=[patch])
    asked = w.wait_kind("question")
    assert w.finish(timeout=30) == 0
    end = next(e for e in w.events if e["kind"] == "question_end")
    assert end == {"kind": "question_end", "text": "", "id": asked["id"]}
    assert [e["state"] for e in w.events if e["kind"] == "time_left"][-1] == "ended"
    assert w.kinds()[-1] == "stopped" and "done" not in w.kinds()


def test_more_than_five_questions_are_asked(bridge, tmp_path):
    # Every question is put to the person: there is no cap per task.
    w = bridge.start(task="Draft an email", scripts={"demo": ASK})
    for n in range(7):
        asked = w.wait_for(lambda e, n=n: e["kind"] == "question" and
                           len([x for x in w.events if x["kind"] == "question"]) > n)
        w.send("answer", id=asked["id"], text="More detail " + str(n))
    w.send("stop")
    assert w.finish(timeout=20) == 0
    assert len([e for e in w.events if e["kind"] == "question"]) >= 7


def test_stop_while_a_question_waits(bridge):
    w = bridge.start(task="Draft an email", scripts={"demo": ASK})
    asked = w.wait_kind("question")
    w.send("stop")
    assert w.finish(timeout=10) == 0
    assert w.kinds()[-1] == "stopped"
    assert len({m["data"]["task_id"] for m in w.trace("to_client", "task.updated")}) == 1
    assert asked["id"]


def test_a_finished_task_asks_nothing(bridge):
    w = bridge.start(task="Draft", scripts={"demo": 'say "All set?"\ndone "Drafted"\n'})
    assert w.finish() == 0
    assert "question" not in w.kinds() and w.kinds()[-1] == "done"


def test_guide_never_waits(bridge):
    # Guide answers and stops; a say there is the answer, not a question. (The
    # fake model runs Dry run only, so this is checked on the switch itself.)
    ctx = TaskContext(dict(desktop=True, mode="guide", vendor="openai", task="x"), None)
    assert not question._enabled(ctx)
    ctx = TaskContext(dict(desktop=True, mode="background", vendor="controls", task="x"), None)
    assert not question._enabled(ctx)


@pytest.mark.parametrize("verbs,expected", [
    (["say"], True), (["click", "say"], True), (["say", "note"], True), (["say", "release"], True),
    (["say", "done"], False), (["click"], False), (["note"], False), ([], False), (["say", "click"], False),
])
def test_what_counts_as_a_question(verbs, expected):
    assert question._ended_by_question(verbs) is expected


def test_a_command_while_waiting_stops_the_task(monkeypatch):
    monkeypatch.setattr(events, "report", lambda *a, **k: None)
    ctx = TaskContext(dict(desktop=True, mode="background", vendor="openai", task="x"), None)
    question._state(ctx)["waiting"] = True
    out = question.lines(ctx, {"type": "computer.commands", "data": {"cmds": [{"cmd_id": "c", "line": "press #2"}]}})
    assert out is question.hooks.DROP and ctx.stopping


def test_answers_are_text_only():
    assert question.clean("  Lunch\n at\tnoon \x00") == "Lunch at noon"
    assert question.clean("x" * 900) is None
    assert question.clean("") is None and question.clean(None) is None and question.clean(7) is None
    text = question.follow_up("Draft", "What?", "Yes, send it")
    assert question.follow_up("a " * 3000 + "and do not send it", "What?", "x").count("and do not send it") == 1   # the whole task
    # The answer is quoted as the person's words; the framing adds no risk words.
    from freefall.decide.local import risky
    assert not risky(text.replace("Yes, send it", ""))


def test_oversized_answer_keeps_the_question_open_for_a_complete_reply():
    ctx = TaskContext(dict(desktop=True, mode="background", vendor="openai", task="x"), None)

    async def go():
        s = question._state(ctx)
        s["future"] = asyncio.get_running_loop().create_future()
        s["open"] = "token"
        edge = "x" * 499 + "\U0001F680"
        for suffix in ("!", "\nDo not send"):
            question.answer(ctx, {"id": "token", "text": edge + suffix})
            assert not s["future"].done() and s["open"] == "token"
        question.answer(ctx, {"id": "token", "text": edge})
        assert s["future"].result() == edge and s["open"] is None

    asyncio.run(go())


def test_an_answer_to_no_open_question_is_ignored():
    ctx = TaskContext(dict(desktop=True, mode="background", vendor="openai", task="x"), None)

    async def go():
        s = question._state(ctx)
        s["future"] = asyncio.get_running_loop().create_future()
        s["open"] = "token"
        question.answer(ctx, {"op": "answer", "id": "other", "text": "hi"})
        assert not s["future"].done()
        question.answer(ctx, {"op": "answer", "id": "token", "text": "hi"})
        assert s["future"].result() == "hi" and s["open"] is None
        question.answer(ctx, {"op": "answer", "id": "token", "text": "again"})
    asyncio.run(go())


def test_stale_follow_up_timer_never_stops_a_newer_question(monkeypatch):
    monkeypatch.setattr(events, "report", lambda *a, **k: None)
    monkeypatch.setattr(question, "FOLLOW_S", 0.05)
    ctx = TaskContext(dict(desktop=True, mode="background", vendor="openai", task="Draft email"), None)

    async def go():
        s = question._state(ctx)
        s["idle"] = asyncio.Event()
        s["idle"].set()
        newer = question.follow_up("Draft email", "Which subject?", "Status")

        def replace_when_sent(kind, data):
            # Replace it at the handoff. Windows may run both short sleeps on the same tick.
            assert kind == "input.text.append" and s["follow"] == data["text"]
            s["follow"] = newer

        ctx.send_to_brain = replace_when_sent
        first = asyncio.ensure_future(question._ask(ctx, "Which recipient?"))
        await asyncio.sleep(0)
        question.answer(ctx, {"op": "answer", "id": s["open"], "text": "Alice"})
        await first
        assert s["follow"] is newer
        assert not ctx.stopping
    asyncio.run(go())
