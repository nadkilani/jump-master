"""Offline checks of the simulated apps, the judge and the learned skills. No model."""

import json

import skills as sk
import world as w


def test_demo_steps_reach_the_wanted_state_and_a_change_does_not():
    for c in w.cases("demo", 6, 0):
        app = w.App(c)
        app.run(w.lines_for(c))
        assert app.judge() == (True, ""), c.id
        short = w.App(c)
        short.run(w.lines_for(c)[:-1])  # the last button is missing
        assert not short.judge()[0]


def test_test_requests_share_no_wording_or_value_with_the_demos():
    for demo, test in w.POOLS.values():
        assert not set(demo) & set(test)
    for f in w.FAMILIES.values():
        assert not set(f.demo) & set(f.test)


def test_each_family_becomes_one_skill_and_its_call_does_the_demo():
    demos = w.cases("demo", 8, 0)
    learned = sk.learn(demos)
    assert len(learned) == len(w.FAMILIES)
    for c in demos:
        app = w.App(c)
        assert sk.run_call(learned, sk.call_for(learned, c), app) == "ran"
        assert app.judge() == (True, ""), c.id


def test_a_right_call_can_do_every_exception():
    """The skill arm is not ruled out of the exceptions by its format."""
    learned = sk.learn(w.cases("demo", 8, 0))
    kinds = {
        n: k
        for a in w.APPS.values()
        for k, ns in (("field", a["fields"]), ("menu", a["menus"]), ("check", a["checks"]))
        for n in ns
    }
    for c in w.cases("exception", 3, 1):
        mine = [s for s in learned if s.app == c.app]
        n, s = next(
            (n, s)
            for n, s in enumerate(mine, 1)
            if s.examples[0][0] in {d.request for d in w.cases("demo", 8, 0) if d.family == c.family}
        )
        args = {k: v for k, v in c.want.items() if k != "button"}
        args |= {k: False for kind, k, _ in s.steps if kind == "check" and k not in args}
        app = w.App(c)
        assert sk.run_call(learned, f"skill {n} {json.dumps(args | {'press': c.want['button']})}", app) == "ran", c.id
        assert app.judge() == (True, ""), (c.id, kinds)


def test_a_skill_stops_untouched_when_a_control_was_renamed():
    learned = sk.learn(w.cases("demo", 8, 0))
    c = next(c for c in w.cases("moved", 1, 1) if c.family == "ride")
    app = w.App(c)
    assert sk.run_call(learned, 'skill 1 {"Paid to": "cab", "Amount": "54"}', app) == "stopped"
    assert not app.pressed and not app.state


def test_false_in_quotes_leaves_a_checkbox_unticked():
    learned = sk.learn(w.cases("demo", 8, 0))
    c = next(c for c in w.cases("exception", 1, 1) if c.family == "ride")
    for no in ("false", '"false"', '"unchecked"'):
        app = w.App(c)
        blanks = f'"Paid to": "{c.want["Paid to"]}", "Amount": "{c.want["Amount"]}"'
        assert sk.run_call(learned, f'skill 1 {{{blanks}, "Reimbursable": {no}}}', app) == "ran"
        assert app.judge() == (True, "")


def test_demo_exceptions_have_a_call_that_does_them_and_differ_from_the_tests():
    learned = sk.learn(w.cases("demo", 8, 0))
    for c in w.cases("demo-odd", 3, 0):
        app = w.App(c)
        assert sk.run_call(learned, sk.call_for(learned, c), app) == "ran"
        assert app.judge() == (True, ""), (c.id, sk.call_for(learned, c))
    for name, odd in w.DEMO_ODD.items():
        tests = w.FAMILIES[name].odd
        assert not {x for x, _ in odd} & {x for x, _ in tests}
        assert not [change for _, change in odd if change in [t for _, t in tests]]
