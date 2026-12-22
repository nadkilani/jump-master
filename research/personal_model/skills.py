"""Skills learned from demonstrations by code, without a model: a readable file a person can edit.

Demos in one app that touch the same controls, and pick the same things, are one skill. What was typed the same way
every time is fixed. What changed is a blank to fill, with any fixed words around it ("with ...").
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from dataclasses import dataclass

from world import App, Case, lines_for


@dataclass
class Skill:
    app: str
    examples: list[tuple[str, dict[str, str]]]  # finished requests, with what went into the blanks
    steps: list[tuple[str, str, str]]  # (kind, control, value); a blank is "{}" inside the value


def _filled(steps: list[tuple[str, str, str]], done: list[tuple[str, str, str]]) -> dict[str, str] | None:
    """What a finished task put in the blanks of `steps`; None when it was not this skill."""
    if [(k, c) for k, c, _ in steps] != [(k, c) for k, c, _ in done]:
        return None
    args = {}
    for (_, control, pattern), (_, _, value) in zip(steps, done):
        pre, blank, post = pattern.partition("{}")
        if not blank and value != pattern:
            return None
        if blank:
            if not (value.startswith(pre) and value.endswith(post)):
                return None
            args[control] = value[len(pre) : len(value) - len(post)]
    return args


def _pattern(values: list[str]) -> str:
    """The words around what changes, cut at word edges: ["with Ana", "with Bo"] -> "with {}"."""
    if len(set(values)) == 1:
        return values[0]
    pre = os.path.commonprefix(values)
    while pre and pre[-1].isalnum():
        pre = pre[:-1]
    rest = [v[len(pre) :] for v in values]
    post = os.path.commonprefix([v[::-1] for v in rest])[::-1]
    while post and post[0].isalnum():
        post = post[1:]
    return pre + "{}" + post


def learn(demos: list[Case]) -> list[Skill]:
    groups: dict[tuple, list[Case]] = defaultdict(list)
    for d in demos:
        groups[(d.app, tuple((k, c, "" if k == "field" else v) for k, c, v in d.steps))].append(d)
    out = []
    for (app, _), ds in groups.items():
        steps = [(k, c, _pattern([d.steps[i][2] for d in ds])) for i, (k, c, _v) in enumerate(ds[0].steps)]
        out.append(Skill(app, [(d.request, _filled(steps, d.steps) or {}) for d in ds[:3]], steps))
    return out


def show(skills: list[Skill], app: str) -> str:
    """This app's skills as the model reads them."""
    out = []
    for n, s in enumerate((s for s in skills if s.app == app), 1):
        blanks = {c: v.replace("{}", "...") for k, c, v in s.steps if k == "field" and "{}" in v}
        out.append(f"skill {n} {json.dumps(blanks)}")
        out += [f'  "{request}" -> skill {n} {json.dumps(args)}' for request, args in s.examples]
        out.append("  already set: " + ", ".join(f"{c} = {v or 'press'}" for _, c, v in s.steps if "{}" not in v))
    return "\n".join(out)


def call_for(skills: list[Skill], case: Case) -> str:
    """The skill call that does a demo, to train on."""
    for n, s in enumerate((s for s in skills if s.app == case.app), 1):
        args: dict | None = _filled(s.steps, case.steps)
        if args is not None:
            # A demo with an exception: what ends up different from what the skill does by itself.
            usual = {c: (v or "press") for _, c, v in case.steps}
            press = next(c for k, c, _ in case.steps if k == "button")
            args |= {c: v for c, v in case.want.items() if c != "button" and usual.get(c) != v}
            args |= {c: False for k, c, _ in s.steps if k == "check" and c not in case.want}
            if case.want["button"] != press:
                args["press"] = case.want["button"]
            return f"skill {n} {json.dumps(args)}"
    raise ValueError(f"no skill does {case.id}")


def _off(value: object) -> bool:
    """A checkbox the model leaves unticked, as true JSON or in words."""
    return str(value).casefold() in ("false", "off", "no", "unchecked")


def run_call(skills: list[Skill], text: str, app: App) -> str:
    """Run `skill 2 {"Amount": "43"}` on a fresh screen. Returns "ran", "stopped" (a control of the skill is not on
    screen: nothing is touched) or "bad" (not a call this file can run)."""
    head, _, rest = text.strip().partition("{")
    parts = head.split()
    mine = [s for s in skills if s.app == app.case.app]
    try:
        skill = mine[int(parts[1]) - 1] if parts[0] == "skill" and int(parts[1]) > 0 else None
        args = json.loads("{" + rest[: rest.rindex("}") + 1])
    except (IndexError, ValueError):
        return "bad"
    if skill is None or not isinstance(args, dict):
        return "bad"
    args = {str(k): v for k, v in args.items()}
    kinds = {e.name: e.role for e in app.entries.values()}
    press = args.pop("press", None)
    steps = []
    for kind, control, pattern in skill.steps:
        given = args.pop(control, None)
        if kind == "button":
            control = press if isinstance(press, str) else control
        elif kind == "check":
            if given is not None and _off(given):
                continue
        elif given is not None:
            pre, _, post = pattern.partition("{}") if "{}" in pattern else ("", "", "")
            value = str(given)
            # The whole value written out is taken as it is.
            pattern = value if (pre or post) and value.startswith(pre) and value.endswith(post) else pre + value + post
        elif "{}" in pattern:
            return "bad"  # a blank left empty
        steps.append((kind, control, pattern))
    # A control the skill does not have, asked for in this request only.
    more = []
    for control, value in args.items():
        role = kinds.get(control)
        if role is None:
            return "stopped"
        if role == "checkbox" and _off(value):
            continue
        more.append(
            ({"field": "field", "combobox": "menu", "checkbox": "check"}.get(role, "button"), control, str(value))
        )
    last = [s for s in steps if s[0] == "button"]
    steps = [s for s in steps if s[0] != "button"] + more + last
    if any(control not in kinds for _, control, _ in steps):
        return "stopped"
    app.run(lines_for(app.case, steps))
    return "ran"
