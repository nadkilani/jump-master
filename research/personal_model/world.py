"""A fictional person's work in four small apps, as text: screens, requests, and what counts as right.

Nothing here is anyone's real data. The person ("a one-person design studio") has habits a general model
cannot know, such as which category a taxi goes under. Each request is a sentence; each answer is the end
state of a simulated app, so any order of steps that ends right counts as right.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

from freefall.live.resolve import ScreenList

# App -> controls in order: (role, name). A menu's choices are picked by name once the menu was clicked.
APPS = {
    "Expenses": {
        "fields": ["Paid to", "Amount", "Date", "Note"],
        "menus": {
            "Category": ["Travel", "Client meals", "Tools", "Office", "Other"],
            "Project": ["Overhead", "Client work", "None"],
        },
        "checks": ["Reimbursable"],
        "buttons": ["Save draft", "Submit now", "Clear form"],
    },
    "Contacts log": {
        "fields": ["Person", "Summary", "Follow up"],
        "menus": {"Type": ["Call", "Intro", "Email", "Meeting"]},
        "checks": ["Private"],
        "buttons": ["Add entry", "Delete entry"],
    },
    "Calendar": {
        "fields": ["Title", "Day", "Length", "Place"],
        "menus": {"Calendar": ["Private", "Work", "Family"]},
        "checks": ["Show as busy"],
        "buttons": ["Save", "Send invite", "Discard"],
    },
    "Tasks": {
        "fields": ["Task", "Due"],
        "menus": {"List": ["Home", "Clients", "Someday"]},
        "checks": ["Starred"],
        "buttons": ["Add", "Archive all"],
    },
}
# What an update of each app renames (the "moved" test set).
RENAMED = {
    "Expenses": {"Save draft": "Keep as draft", "Paid to": "Merchant"},
    "Contacts log": {"Add entry": "Add to log", "Follow up": "Next contact"},
    "Calendar": {"Save": "Save event", "Send invite": "Save and invite", "Length": "Minutes"},
    "Tasks": {"Add": "Add task", "List": "Board"},
}
EXTRA = ["Help", "Print", "Settings", "Search", "Back", "Minimize", "Close", "Share", "View history", "Export"]

# The person's rules in their own words, at most five short lines an app: what the app's notes hold today.
NOTES = {
    "Expenses": [
        "Rides (taxi, Uber, train): Category is Travel and tick Reimbursable.",
        'Meals with someone: Category is Client meals and the Note is "with" and the name.',
        "Software renewals: Category is Tools and Project is Overhead.",
        "Paid to is the company or place. Amount is the number only.",
        "Finish with Save draft, never Submit now.",
    ],
    "Contacts log": [
        "After I talk to someone: Type is Call, Summary is the topic, Follow up is in 2 weeks.",
        'New intro: Type is Intro, Summary is "From" and the company, tick Private, Follow up is next Monday.',
        "Finish with Add entry.",
    ],
    "Calendar": [
        'Time for my own work: Title is "Focus:" and the work, Length 90, Calendar Private, tick Show as busy, then Save.',
        'Catch-ups: Title is the name and "catch-up", Length 25, Calendar Work, then Send invite.',
    ],
    "Tasks": [
        "Reminders for me: List is Home and Due is Saturday, then Add.",
        'A client wants something: Task is the thing and the client in brackets, like "Logo (Acme)", List is Clients, '
        "Due is the day they said, tick Starred, then Add.",
    ],
}

POOLS = {
    # name: (values the person used while the demos were recorded, values kept for the tests)
    "ride": (["Uber", "taxi", "train", "Lyft"], ["cab", "Bolt", "airport shuttle", "Amtrak"]),
    "amt": (["43", "18.50", "12", "27.80", "61", "9.75", "35", "22.40"], ["54", "16.25", "71", "8.90", "39.60", "112"]),
    "person": (
        ["Priya", "Marcus Bell", "Elena", "Tom Reyes", "Aiko", "Dana Lee", "Samir"],
        ["Ingrid Voss", "Paolo", "Yusuf", "Grace Kim", "Owen", "Beatriz Lima"],
    ),
    "place": (["Bluebird Cafe", "Noodle House", "The Larder", "Osteria Tre"], ["Copper Pot", "Saffron", "Pier Nine"]),
    "tool": (["Figma", "Dropbox", "Notion", "Zoom"], ["Slack", "Webflow", "Canva", "Miro"]),
    "topic": (
        ["the spring catalog", "pricing", "the new website", "contract terms", "photo rights"],
        ["the packaging samples", "a delayed launch", "the trade show booth", "hiring a writer"],
    ),
    "company": (["Northwind", "Acme", "Lumen Labs", "Fern & Co"], ["Harbor Press", "Tidewater", "Quill Group"]),
    "work": (
        ["the logo drafts", "invoices", "the brochure", "taxes"],
        ["the pitch deck", "color tests", "the style guide"],
    ),
    "day": (["Monday", "Tuesday", "Thursday", "Friday"], ["Wednesday", "Sunday", "March 4"]),
    "errand": (
        ["buy printer paper", "call the landlord", "renew the car tag", "water the plants"],
        ["pick up the dry cleaning", "book the dentist", "fix the desk lamp"],
    ),
    "thing": (
        ["a new banner", "the final files", "three mockups", "a quote"],
        ["revised labels", "a photo list", "two icons"],
    ),
}


@dataclass
class Family:
    app: str
    demo: list[str]  # wordings used in the demos
    test: list[str]  # wordings kept for the tests
    steps: list[tuple[str, str, str]]  # (kind, control, value with {slots})
    odd: list[tuple[str, dict[str, str | None]]] = field(default_factory=list)  # (added words, changed end state)


FAMILIES = {
    "ride": Family(
        "Expenses",
        [
            "Log the {ride}, {amt} dollars.",
            "I took a {ride}, it was {amt}.",
            "Add {amt} for the {ride}.",
            "{ride} this morning, {amt} dollars.",
        ],
        [
            "Put in {amt} dollars for the {ride} I just took.",
            "The {ride} came to {amt}.",
            "Expense for a {ride}: {amt}.",
        ],
        [
            ("field", "Paid to", "{ride}"),
            ("field", "Amount", "{amt}"),
            ("menu", "Category", "Travel"),
            ("check", "Reimbursable", "on"),
            ("button", "Save draft", ""),
        ],
        [
            (" This one is not reimbursable.", {"Reimbursable": None}),
            (" And submit it now.", {"button": "Submit now"}),
            (' Add the note "late flight".', {"Note": "late flight"}),
        ],
    ),
    "meal": Family(
        "Expenses",
        [
            "Lunch with {person} at {place}, {amt} dollars.",
            "I had dinner with {person} at {place}, {amt}.",
            "Log {amt} at {place}, lunch with {person}.",
            "{place} with {person} was {amt}.",
        ],
        [
            "Took {person} to {place} and paid {amt}.",
            "Breakfast at {place} with {person} came to {amt} dollars.",
            "Expense {amt}, a meal with {person} at {place}.",
        ],
        [
            ("field", "Paid to", "{place}"),
            ("field", "Amount", "{amt}"),
            ("menu", "Category", "Client meals"),
            ("field", "Note", "with {person}"),
            ("button", "Save draft", ""),
        ],
        [
            (" Put it under the project Client work.", {"Project": "Client work"}),
            (" Make the category Other.", {"Category": "Other"}),
            (" And mark it reimbursable.", {"Reimbursable": "on"}),
        ],
    ),
    "software": Family(
        "Expenses",
        [
            "{tool} renewed, {amt} dollars.",
            "Log the {tool} subscription, {amt}.",
            "I paid {amt} for {tool} this month.",
            "The {tool} bill is {amt}.",
        ],
        [
            "{tool} charged me {amt} for the subscription.",
            "Another month of {tool}, {amt} dollars.",
            "Add the {tool} renewal at {amt}.",
        ],
        [
            ("field", "Paid to", "{tool}"),
            ("field", "Amount", "{amt}"),
            ("menu", "Category", "Tools"),
            ("menu", "Project", "Overhead"),
            ("button", "Save draft", ""),
        ],
        [
            (" Use the project Client work.", {"Project": "Client work"}),
            (" Set the date to June 1.", {"Date": "June 1"}),
            (" And submit it now.", {"button": "Submit now"}),
        ],
    ),
    "call": Family(
        "Contacts log",
        [
            "I just spoke to {person} about {topic}.",
            "Log a call with {person} about {topic}.",
            "Had {person} on the phone about {topic}.",
            "{person} called about {topic}.",
        ],
        [
            "Got off the phone with {person}, we talked about {topic}.",
            "Note my call with {person} on {topic}.",
            "{person} rang to discuss {topic}.",
        ],
        [
            ("menu", "Type", "Call"),
            ("field", "Person", "{person}"),
            ("field", "Summary", "{topic}"),
            ("field", "Follow up", "in 2 weeks"),
            ("button", "Add entry", ""),
        ],
        [
            (" Follow up tomorrow instead.", {"Follow up": "tomorrow"}),
            (" Keep it private.", {"Private": "on"}),
            (" It was an email, not a call.", {"Type": "Email"}),
        ],
    ),
    "intro": Family(
        "Contacts log",
        [
            "New intro, {person} from {company}.",
            "I was introduced to {person} from {company}.",
            "Add an intro to {person} at {company}.",
            "Met {person} of {company} through a friend.",
        ],
        [
            "Someone connected me with {person} from {company}.",
            "Log a new introduction: {person}, {company}.",
            "{person} at {company} was introduced to me.",
        ],
        [
            ("menu", "Type", "Intro"),
            ("field", "Person", "{person}"),
            ("field", "Summary", "From {company}"),
            ("check", "Private", "on"),
            ("field", "Follow up", "next Monday"),
            ("button", "Add entry", ""),
        ],
        [
            (" Follow up in a month.", {"Follow up": "in a month"}),
            (" It does not need to be private.", {"Private": None}),
            (" Make the type Meeting.", {"Type": "Meeting"}),
        ],
    ),
    "focus": Family(
        "Calendar",
        [
            "Block time for {work} on {day}.",
            "I need time on {day} for {work}.",
            "Put {work} on my calendar {day}.",
            "Hold {day} for {work}.",
        ],
        [
            "Set aside time {day} to do {work}.",
            "{day} I want to work on {work}.",
            "Reserve some time for {work}, {day}.",
        ],
        [
            ("field", "Title", "Focus: {work}"),
            ("field", "Day", "{day}"),
            ("field", "Length", "90"),
            ("menu", "Calendar", "Private"),
            ("check", "Show as busy", "on"),
            ("button", "Save", ""),
        ],
        [
            (" Only 45 minutes.", {"Length": "45"}),
            (" Put it on the Work calendar.", {"Calendar": "Work"}),
            (" The place is the library.", {"Place": "the library"}),
        ],
    ),
    "catchup": Family(
        "Calendar",
        [
            "Set up a catch-up with {person} on {day}.",
            "Catch-up with {person} {day}.",
            "Invite {person} for a catch-up {day}.",
            "Get {person} on the calendar for {day}.",
        ],
        [
            "Schedule {person} and me to catch up {day}.",
            "Let's catch up with {person} on {day}.",
            "Find {day} for a chat with {person}.",
        ],
        [
            ("field", "Title", "{person} catch-up"),
            ("field", "Day", "{day}"),
            ("field", "Length", "25"),
            ("menu", "Calendar", "Work"),
            ("button", "Send invite", ""),
        ],
        [
            (" Make it 60 minutes.", {"Length": "60"}),
            (" Just save it, no invite.", {"button": "Save"}),
            (" At the studio.", {"Place": "the studio"}),
        ],
    ),
    "errand": Family(
        "Tasks",
        [
            "Remind me to {errand}.",
            "I have to {errand}.",
            "Don't let me forget to {errand}.",
            "Add {errand} to my list.",
        ],
        ["I need to remember to {errand}.", "Note to self: {errand}.", "At some point I should {errand}."],
        [("field", "Task", "{errand}"), ("menu", "List", "Home"), ("field", "Due", "Saturday"), ("button", "Add", "")],
        [
            (" By Tuesday.", {"Due": "Tuesday"}),
            (" Star it.", {"Starred": "on"}),
            (" It goes on the Someday list.", {"List": "Someday"}),
        ],
    ),
    "ask": Family(
        "Tasks",
        [
            "{company} wants {thing} by {day}.",
            "{company} asked for {thing} by {day}.",
            "I owe {company} {thing} on {day}.",
            "Send {company} {thing} by {day}.",
        ],
        [
            "{thing} for {company}, due {day}.",
            "By {day} I promised {company} {thing}.",
            "{company} is waiting for {thing}, they need it {day}.",
        ],
        [
            ("field", "Task", "{thing} ({company})"),
            ("menu", "List", "Clients"),
            ("field", "Due", "{day}"),
            ("check", "Starred", "on"),
            ("button", "Add", ""),
        ],
        [(" No need to star it.", {"Starred": None}), (" Put it on the Someday list.", {"List": "Someday"})],
    ),
}


# Exceptions for the demos of the `x` arms: other words than the tests', and for each kind other changes wherever the
# app has another control to change (the Contacts log and Tasks are too small, so there only the value differs).
DEMO_ODD: dict[str, list[tuple[str, dict[str, str | None]]]] = {
    "ride": [(" Date it May 2.", {"Date": "May 2"}), (" Count that toward Client work.", {"Project": "Client work"})],
    "meal": [
        (" Send that one in right away with Submit now.", {"button": "Submit now"}),
        (" It was on April 9.", {"Date": "April 9"}),
    ],
    "software": [
        (" File this one as Office.", {"Category": "Office"}),
        (" I get this one reimbursed.", {"Reimbursable": "on"}),
        (' Write "yearly plan" in the note.', {"Note": "yearly plan"}),
    ],
    "call": [(" Really we had a Meeting.", {"Type": "Meeting"}), (" Chase it on Friday.", {"Follow up": "Friday"})],
    "intro": [(" Check back in ten days.", {"Follow up": "in ten days"}), (" We met by Email.", {"Type": "Email"})],
    "focus": [
        (" Don't show me as busy.", {"Show as busy": None}),
        (" Use Send invite for this one.", {"button": "Send invite"}),
        (" This goes with the Family things.", {"Calendar": "Family"}),
    ],
    "catchup": [
        (" Show me as busy for it.", {"Show as busy": "on"}),
        (" It's a Family thing.", {"Calendar": "Family"}),
    ],
    "errand": [(" It has to happen on Friday.", {"Due": "Friday"}), (" File it with Clients.", {"List": "Clients"})],
    "ask": [(" File it under Home.", {"List": "Home"})],
}


@dataclass
class Case:
    id: str
    group: str  # demo, demo-odd, familiar, exception, moved
    family: str
    app: str
    request: str
    elements: list[dict]
    want: dict[str, str]  # the end state: control -> value, and "button" -> the one pressed last
    steps: list[tuple[str, str, str]]  # one right way, for the demos

    def screen(self) -> tuple[str, dict[int, object]]:
        return ScreenList().build(self.elements)


def _controls(app: str, rng: random.Random, renamed: dict[str, str]) -> list[dict]:
    spec = APPS[app]
    form = [("field", n) for n in spec["fields"]] + [("combobox", n) for n in spec["menus"]]
    form += [("checkbox", n) for n in spec["checks"]] + [("button", n) for n in spec["buttons"]]
    if renamed:
        rng.shuffle(form)
    around = [("button", n) for n in rng.sample(EXTRA, 6)] + [
        ("text", f"{app} window"),
        ("text", rng.choice(["Ready", "Synced", "3 items"])),
    ]
    cut = rng.randint(0, len(around))
    out = []
    for i, (role, name) in enumerate(around[:cut] + form + around[cut:]):
        e = {"role": role, "title": renamed.get(name, name), "x": 100, "y": 10 + 40 * i, "w": 200, "h": 30}
        if role == "combobox":
            e["value"] = "Choose"
        elif role == "checkbox":
            e["value"] = "unchecked"
        out.append(e)
    return out


def _case(group: str, name: str, i: int, rng: random.Random) -> Case:
    fam, held = FAMILIES[name], not group.startswith("demo")
    slots = {k: rng.choice(v[1 if held else 0]) for k, v in POOLS.items()}
    words = fam.test if held else fam.demo
    request = words[i % len(words)].format(**slots)
    request = request[0].upper() + request[1:]
    steps = [(kind, c, v.format(**slots)) for kind, c, v in fam.steps]
    want = {("button" if kind == "button" else c): (c if kind == "button" else v) for kind, c, v in steps}
    if group in ("exception", "demo-odd"):
        odd = fam.odd if group == "exception" else DEMO_ODD[name]
        extra, change = odd[i % len(odd)]
        request += extra
        for control, value in change.items():
            if value is None:
                want.pop(control)
            else:
                want[control] = value
        steps = steps if group == "demo-odd" else []
    renamed = RENAMED[fam.app] if group == "moved" else {}
    want = {
        ("button" if k == "button" else renamed.get(k, k)): (renamed.get(v, v) if k == "button" else v)
        for k, v in want.items()
    }
    return Case(f"{group}-{name}-{i}", group, name, fam.app, request, _controls(fam.app, rng, renamed), want, steps)


def cases(group: str, each: int, seed: int) -> list[Case]:
    """`each` cases for every family, the same ones for the same seed."""
    rng = random.Random(f"{group}-{seed}")
    out = [_case(group, name, i, rng) for name in FAMILIES for i in range(each)]
    return out


# --- the simulated app ---------------------------------------------------------------------------------------

_CLICK = re.compile(r'^(?:click|double)\s+(?:#(\d+)|@"(.+)")$', re.I)
_TYPE = re.compile(r'^type\s+"(.*)"$', re.I | re.S)


def _same(a: str, b: str) -> bool:
    def norm(t: str) -> str:
        t = re.sub(r"\s+", " ", t).strip().rstrip(".").casefold()
        return re.sub(r"^(the|a|an) ", "", t)  # "brochure" for "the brochure" is fine

    return norm(a) == norm(b)


class App:
    """Runs command lines against one case and keeps the end state."""

    def __init__(self, case: Case):
        self.case = case
        self.text, self.entries = case.screen()
        self.state: dict[str, str] = {}
        self.pressed: list[str] = []
        self.wrong: list[str] = []  # lines that hit nothing or something not asked for
        self.focus = self.open_menu = ""
        spec = APPS[case.app]
        renamed = RENAMED[case.app] if case.group == "moved" else {}
        self.menus = {renamed.get(k, k): v for k, v in spec["menus"].items()}

    def names(self) -> set[str]:
        return {e.name for e in self.entries.values()}

    def run(self, lines: list[str]) -> None:
        for line in lines:
            self._one(line.strip())

    def _one(self, line: str) -> None:
        if m := _TYPE.match(line):
            if self.focus:
                self.state[self.focus] = m.group(1)
            else:
                self.wrong.append(line)
            return
        m = _CLICK.match(line)
        if not m:
            self.wrong.append(line)
            return
        n, name = m.groups()
        if n:
            e = self.entries.get(int(n))
            role, name = (e.role, e.name) if e else ("", "")
        else:
            role = next((e.role for e in self.entries.values() if _same(e.name, name)), "")
            if not role and self.open_menu:
                pick = next((o for o in self.menus[self.open_menu] if _same(o, name)), None)
                if pick:
                    self.state[self.open_menu], self.open_menu = pick, ""
                    return
            name = next((e.name for e in self.entries.values() if _same(e.name, name)), name)
        self.focus = ""
        if role == "field":
            self.focus = name
        elif role == "combobox":
            self.open_menu = name
        elif role == "checkbox":
            if self.state.pop(name, None) is None:
                self.state[name] = "on"
        elif role == "button":
            self.pressed.append(name)
        else:
            self.wrong.append(line)

    def judge(self) -> tuple[bool, str]:
        """Right only when the end state is exactly the wanted one and one button was pressed, the wanted one."""
        want = dict(self.case.want)
        button = want.pop("button")
        if self.pressed != [button]:
            return False, f"pressed {self.pressed}, wanted {button!r}"
        for control in {**want, **self.state}:
            if not _same(self.state.get(control, ""), want.get(control, "")):
                return False, f"{control}: {self.state.get(control, '')!r}, wanted {want.get(control, '')!r}"
        if self.wrong:
            return False, f"stray lines {self.wrong}"
        return True, ""


def lines_for(case: Case, steps: list[tuple[str, str, str]] | None = None) -> list[str]:
    """The command lines for steps, with the numbers of this case's screen."""
    _, entries = case.screen()
    number = {e.name: e.n for e in entries.values()}
    out: list[str] = []
    for kind, control, value in case.steps if steps is None else steps:
        out.append(f"click #{number[control]}")
        if kind == "field":
            out.append(f'type "{value}"')
        elif kind == "menu":
            out.append(f'click @"{value}"')
    return out
