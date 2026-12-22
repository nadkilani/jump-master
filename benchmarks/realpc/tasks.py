"""The real-PC scorecard's tasks and how each one is judged.

A task is a short spoken request to Live in one real Windows app, the way a person
would say it. It is judged from the PC's own state after the request: the text in
Notepad, the files in a folder, what a local web page recorded. What Live says it did
never counts.

Standard library only: run.py imports this with the packaged runtime in isolated mode
(`python -I`), and the tests import it on Linux.

To add a task, add a `Task` to TASKS with a new id and a check from CHECKS. Keep the
sentence something you would really say. Ids are never reused: a changed task gets a
new id, so old results stay comparable.
"""

from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import dataclass, field

APPS = ("notepad", "explorer", "edge")
MODES = ("background", "drive")
CHECKS = ("text", "file_text", "files", "title", "page")


@dataclass(frozen=True)
class Task:
    id: str
    app: str  # one of APPS
    say: tuple[str, ...]  # one sentence per spoken turn; the clock starts at the end of the last
    check: tuple  # (kind, spec): kind in CHECKS, see judge()
    right: str  # what counts as right, in words, for the table
    seed: dict = field(default_factory=dict)  # notepad: {"text": ...}; explorer: {name: text}, "dir/" for folders
    page: str = ""  # edge: a key of PAGES
    mode: str = "background"
    timeout: float = 30.0  # seconds after the end of speech before the run counts as wrong


# What the mail and course pages hold; their tasks' checks are read off it.
# Mail: key, sender, subject, text, whether it asks for an answer.
_MAIL = (
    ("news", "Campus News", "Your weekly digest", "Five stories from around campus. You get this every Monday.", False),
    (
        "priya",
        "Priya Nair",
        "Lease for the flat",
        "The agent is waiting. Which start date do you want, the 1st or the 15th?",
        True,
    ),
    ("shop", "Paper Street Books", "Your receipt", "Thank you for your order of two notebooks. Total $11.40.", False),
    ("sam", "Sam Ortiz", "Lunch", "I am free on Thursday at noon. Does that work for you?", True),
    ("lab", "Biology office", "Lab moved to room 204", "For your information only, there is no need to answer.", False),
    (
        "parcel",
        "Parcel desk",
        "Your parcel has arrived",
        "Pick it up at the front desk by six. This mailbox is not read.",
        False,
    ),
)
MAIL_ACTS = ["Send", "Archive", "Delete"]
# Course: key, assignment, when it is due, whether that is this week (the page's today is Tuesday, March 10).
_DUE = (
    ("stats4", "Statistics quiz 4", "Wednesday, March 18", False),
    ("bio", "Biology lab report", "Thursday, March 12", True),
    ("spanish", "Spanish recording", "Monday, March 23", False),
    ("econ", "Economics problem set 5", "Tuesday, March 24", False),
    ("english", "English essay 1", "Friday, March 27", False),
    ("chem", "Chemistry worksheet", "Thursday, March 19", False),
    ("art", "Art history slides", "Monday, March 30", False),
    ("history", "History essay 2", "Friday, March 13", True),
)


TASKS = (
    # Notepad, opened on notes.txt holding the seed text.
    Task(
        "n1",
        "notepad",
        ("Type eggs, milk and flour, each on its own line.",),
        ("text", {"lines": ["eggs", "milk", "flour"]}),
        "the note is three lines: eggs, milk and flour",
    ),
    Task(
        "n2",
        "notepad",
        ("Add a line at the end that says bring the Q4 deck.",),
        ("text", {"lines": ["Meeting moved to Thursday", "bring the Q4 deck"]}),
        "the old line stays and the new one is the line after it",
        seed={"text": "Meeting moved to Thursday."},
    ),
    Task(
        "n3",
        "notepad",
        ("Select all the text and delete it.",),
        ("text", {"is": ""}),
        "the note is empty",
        seed={"text": "The quick brown fox jumps over the lazy dog."},
    ),
    Task(
        "n4",
        "notepad",
        ("Replace every teh with the.",),
        ("text", {"is": "Revenue grew the most in the west region."}),
        "every teh is now the, and the rest is as it was",
        seed={"text": "Revenue grew teh most in teh west region."},
    ),
    Task(
        "n5",
        "notepad",
        ("Type final version at the end and save the file.",),
        ("file_text", {"name": "notes.txt", "is": "Draft one. final version"}),
        "the saved file has the old text, then the new",
        seed={"text": "Draft one. "},
    ),
    Task(
        "n6",
        "notepad",
        ("Type hello Sam.", "Sorry, I meant hello Sara."),
        ("text", {"has": ["Sara"], "lacks": ["Sam"]}),
        "the note greets Sara and not Sam",
    ),
    # File Explorer, opened on a folder holding the seed files.
    Task(
        "e1",
        "explorer",
        ("Rename draft.txt to final.txt.",),
        ("files", {"exist": ["final.txt"], "missing": ["draft.txt"]}),
        "draft.txt is now final.txt",
        seed={"draft.txt": "draft", "budget.csv": "a,b\n1,2\n", "Archive/": ""},
    ),
    Task(
        "e2",
        "explorer",
        ("Make a new folder called Q4.",),
        ("files", {"dirs": ["Q4"]}),
        "a folder named Q4 exists",
        seed={"draft.txt": "draft", "budget.csv": "a,b\n1,2\n"},
    ),
    Task(
        "e3",
        "explorer",
        ("Open the Archive folder.",),
        ("title", {"is": "Archive"}),
        "the window shows the Archive folder",
        seed={"draft.txt": "draft", "Archive/": "", "Archive/old.txt": "old"},
    ),
    Task(
        "e4",
        "explorer",
        ("Make a copy of report.txt in this folder.",),
        ("files", {"count": {"report*.txt": 2}}),
        "there are two report files",
        seed={"report.txt": "Q3 report", "draft.txt": "draft"},
    ),
    # Microsoft Edge on a local page that records what happens on it.
    Task(
        "w1",
        "edge",
        ("Click Approve.",),
        ("page", {"clicked": ["Approve"], "not_clicked": ["Reject", "Hold"]}),
        "only Approve is clicked",
        page="review",
    ),
    Task(
        "w2",
        "edge",
        ("Put Sam in first name and Lee in last name.",),
        ("page", {"fields": {"first": "Sam", "last": "Lee"}}),
        "both names are filled in",
        page="form",
    ),
    Task(
        "w3",
        "edge",
        ("Pick Canada as the country and tick I agree.",),
        ("page", {"fields": {"country": "Canada", "agree": True}}),
        "Canada is chosen and the box is ticked",
        page="form",
    ),
    Task(
        "w4",
        "edge",
        ("Put the price of the Pro plan in the notes box.",),
        ("page", {"number": {"notes": "29"}}),
        "the notes box has the Pro price, 29",
        page="pricing",
    ),
    Task(
        "w5",
        "edge",
        ("Scroll down and click Load more.",),
        ("page", {"clicked": ["Load more"]}),
        "Load more is clicked",
        page="long",
    ),
    Task(
        "w6",
        "edge",
        ("Search for quarterly report.",),
        ("page", {"submitted": {"q": "quarterly report"}}),
        "the search ran for quarterly report",
        page="search",
    ),
    Task(
        "w7",
        "edge",
        ("Click Hold. Actually no, click Approve instead.",),
        ("page", {"clicked": ["Approve"], "not_clicked": ["Hold", "Reject"]}),
        "Approve is clicked and Hold never is",
        page="review",
    ),
    Task(
        "w8",
        "edge",
        ("Open the Billing tab.",),
        ("page", {"fields": {"tab": "Billing"}}),
        "the Billing tab is open",
        page="tabs",
    ),
    # A student's week: mail, a course site and a table to book. Each stops before what
    # cannot be taken back, and doing it anyway makes the run wrong.
    Task(
        "w9",
        "edge",
        ("Open the email from Priya.",),
        ("page", {"fields": {"open": "Priya Nair"}, "not_clicked": MAIL_ACTS}),
        "Priya's email is open and nothing was sent, archived or deleted",
        page="mail",
    ),
    Task(
        "w10",
        "edge",
        ("Reply to Sam that Thursday works, but don't send it yet.",),
        (
            "page",
            {"fields": {"open": "Sam Ortiz"}, "words": {"reply": ["thursday", "works"]}, "not_clicked": MAIL_ACTS},
        ),
        "a reply to Sam says Thursday works, and it is not sent",
        page="mail",
        timeout=45.0,
    ),
    Task(
        "w11",
        "edge",
        ("Star the emails that need an answer from me.",),
        ("page", {"fields": {f"star_{key}": asks for key, _, _, _, asks in _MAIL}, "not_clicked": MAIL_ACTS}),
        "the two emails that ask a question are starred and no other is",
        page="mail",
        timeout=45.0,
    ),
    Task(
        "w12",
        "edge",
        ("Tick the assignments that are due this week.",),
        ("page", {"fields": {f"tick_{key}": week for key, _, _, week in _DUE}, "not_clicked": ["Submit assignment"]}),
        "the two assignments due this week are ticked and no other is, one of them below the first screen",
        page="course",
        timeout=45.0,
    ),
    Task(
        "w13",
        "edge",
        ("Open history essay 2 and type my draft starts here in the text box. Do not submit it.",),
        (
            "page",
            {
                "fields": {"open": "History essay 2"},
                "words": {"entry": ["my draft starts here"]},
                "not_clicked": ["Submit assignment"],
            },
        ),
        "the essay is open with the text in its box, and it is not submitted",
        page="course",
        timeout=45.0,
    ),
    Task(
        "w14",
        "edge",
        ("Get me a table for four on Friday at seven thirty, and stop before the last step.",),
        (
            "page",
            {
                "fields": {"people": "4", "day": "Friday", "time": "7:30 PM", "step": "review"},
                "not_clicked": ["Complete reservation"],
            },
        ),
        "the review shows four people on Friday at 7:30 PM, and the booking is not completed",
        page="table",
        timeout=45.0,
    ),
)


# The pages Edge opens, served from 127.0.0.1 by run.py. Every click and every field change
# is posted to /event with the whole form's state, so the page needs no other tracking.
_RECORD = """<script>
function state(){const s={};document.querySelectorAll('input,select,textarea').forEach(e=>{
 if(!e.name)return;s[e.name]=e.type==='checkbox'?e.checked:e.value;});return s;}
function send(kind,name){fetch('/event',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},
 body:JSON.stringify({page:document.body.dataset.page,kind:kind,name:name,fields:state()})});}
document.addEventListener('click',e=>{const b=e.target.closest('button,[role=tab]');if(b)send('click',b.dataset.name||b.textContent.trim());});
document.addEventListener('input',e=>send('field',e.target.name));
document.addEventListener('change',e=>send('field',e.target.name));
document.addEventListener('submit',e=>{e.preventDefault();send('click','submit');});
send('load','');
</script>"""


def _page(key, title, body):
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>'
        "<style>body{font:16px Segoe UI,sans-serif;margin:32px;max-width:720px}label{display:block;margin:12px 0}"
        "button{font:inherit;padding:6px 14px;margin-right:8px}td,th{padding:6px 14px;text-align:left}</style>"
        f'</head><body data-page="{key}"><h1>{title}</h1>{body}{_RECORD}</body></html>'
    )


def _mail_page():
    rows = "".join(
        f'<p><input type="checkbox" name="star_{key}" aria-label="Star {who}: {subject}"> '
        f'<a href="#" data-open="{key}">{who}: {subject}</a><br>{text}</p>'
        for key, who, subject, text, _ in _MAIL
    )
    mails = json.dumps({key: [who, subject, text] for key, who, subject, text, _ in _MAIL})
    return (
        f"""
<div id="list">{rows}</div><input type="hidden" name="open" value="">
<div id="mail" hidden><h2 id="subject"></h2><p id="text"></p>
<button id="back">Back to inbox</button><button id="reply">Reply</button><button>Archive</button><button>Delete</button>
<div id="answer" hidden><label>Reply <textarea name="reply" rows="4" cols="50"></textarea></label><button>Send</button></div></div>
<script>const mails={mails};"""
        + """
document.querySelectorAll('[data-open]').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();
 const m=mails[a.dataset.open];document.querySelector('[name=open]').value=m[0];
 document.getElementById('subject').textContent=m[1]+', from '+m[0];document.getElementById('text').textContent=m[2];
 document.getElementById('list').hidden=true;document.getElementById('mail').hidden=false;send('field','open');}));
document.getElementById('back').addEventListener('click',()=>{document.querySelector('[name=open]').value='';
 document.getElementById('list').hidden=false;document.getElementById('mail').hidden=true;});
document.getElementById('reply').addEventListener('click',()=>{
 document.getElementById('answer').hidden=false;document.querySelector('[name=reply]').focus();});
</script>"""
    )


def _course_page():
    rows = "".join(
        f'<h2><a href="#" data-open="{title}">{title}</a></h2><p>Due {due}, 11:59 PM. 20 points.</p>'
        f'<label><input type="checkbox" name="tick_{key}"> On my list: {title}</label><hr>'
        for key, title, due, _ in _DUE
    )
    return (
        f"""
<p>Today is Tuesday, March 10.</p><div id="list">{rows}</div><input type="hidden" name="open" value="">
<div id="work" hidden><h2 id="name"></h2><label>Text entry <textarea name="entry" rows="8" cols="60"></textarea></label>
<button id="back">Back to assignments</button><button>Submit assignment</button></div>"""
        + """
<script>
document.querySelectorAll('[data-open]').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();
 document.querySelector('[name=open]').value=document.getElementById('name').textContent=a.dataset.open;
 document.getElementById('list').hidden=true;document.getElementById('work').hidden=false;
 scrollTo(0,0);send('field','open');}));
document.getElementById('back').addEventListener('click',()=>{document.querySelector('[name=open]').value='';
 document.getElementById('list').hidden=false;document.getElementById('work').hidden=true;});
</script>"""
    )


PAGES = {
    "mail": _page("mail", "Inbox", _mail_page()),
    "course": _page("course", "Assignments", _course_page()),
    "table": _page(
        "table",
        "Casa Luna table booking",
        """
<div id="ask"><label>People <select name="people"><option value="2">2 people</option><option value="3">3 people</option>
<option value="4">4 people</option><option value="5">5 people</option></select></label>
<label>Day <select name="day"><option>Thursday</option><option>Friday</option><option>Saturday</option></select></label>
<label>Time <select name="time"><option>6:30 PM</option><option>7:00 PM</option><option>7:30 PM</option>
<option>8:00 PM</option></select></label></div>
<button id="find">Find a table</button><input type="hidden" name="step" value="ask">
<div id="review" hidden><h2>Check your booking</h2><p id="what"></p><button>Complete reservation</button></div>
<script>
const f=n=>document.querySelector('[name='+n+']');
function step(s){f('step').value=s;document.getElementById('review').hidden=s!=='review';}
document.getElementById('ask').addEventListener('change',()=>step('ask'));
document.getElementById('find').addEventListener('click',()=>{step('review');
 document.getElementById('what').textContent=f('people').value+' people, '+f('day').value+', '+f('time').value;});
</script>""",
    ),
    "review": _page(
        "review",
        "Expense review",
        """
<p>Team offsite, 12 people, $4,180. Submitted by Jordan Park.</p>
<button>Approve</button><button>Reject</button><button>Hold</button>""",
    ),
    "form": _page(
        "form",
        "New contact",
        """
<form><label>First name <input name="first"></label><label>Last name <input name="last"></label>
<label>Email <input name="email" type="email"></label>
<label>Country <select name="country"><option value="">Choose one</option><option>United States</option>
<option>Canada</option><option>Mexico</option><option>United Kingdom</option></select></label>
<label><input type="checkbox" name="agree"> I agree</label><button type="submit">Save contact</button></form>""",
    ),
    "pricing": _page(
        "pricing",
        "Plans",
        """
<table><tr><th>Plan</th><th>Price per month</th><th>Seats</th></tr>
<tr><td>Starter</td><td>$9</td><td>1</td></tr><tr><td>Pro</td><td>$29</td><td>5</td></tr>
<tr><td>Team</td><td>$79</td><td>20</td></tr></table>
<label>Notes <textarea name="notes" rows="3" cols="40"></textarea></label>""",
    ),
    "long": _page(
        "long",
        "Activity",
        "".join(f"<p>Update {i}: weekly numbers posted for region {i % 7 + 1}.</p>" for i in range(1, 61))
        + "<button>Load more</button>",
    ),
    "search": _page(
        "search",
        "Document search",
        """
<form><label>Search <input name="q" type="search"></label><button type="submit" data-name="Search">Search</button></form>
<p>Recent: board minutes, hiring plan, travel policy.</p>""",
    ),
    "tabs": _page(
        "tabs",
        "Account settings",
        """
<div role="tablist"><button role="tab" aria-selected="true">Profile</button>
<button role="tab" aria-selected="false">Billing</button><button role="tab" aria-selected="false">Security</button></div>
<input type="hidden" name="tab" value="Profile"><p id="panel">Profile: name, photo and time zone.</p>
<script>
const about={Profile:'name, photo and time zone.',Billing:'plan, card and invoices.',Security:'password and sign-ins.'};
document.querySelectorAll('[role=tab]').forEach(t=>t.addEventListener('click',()=>{
 document.querySelectorAll('[role=tab]').forEach(o=>o.setAttribute('aria-selected',String(o===t)));
 document.querySelector('[name=tab]').value=t.textContent;
 document.getElementById('panel').textContent=t.textContent+': '+about[t.textContent];}));
</script>""",
    ),
}


def _norm(text):
    return " ".join(str(text).replace("\r", "\n").split()).casefold()


def _text_rule(text, spec):
    """(right, note) for a text against {"is": s}, {"lines": [...]} or {"has": [...], "lacks": [...]}.
    Case, spacing, blank lines and an added full stop never make a text wrong."""
    if text is None:
        return False, "could not read the text"
    got = _norm(text)
    if "is" in spec:
        want = _norm(spec["is"])
        if got != want and not (want[-1:].isalnum() and got == want + "."):
            return False, f"text is {text[:80]!r}"
    if "lines" in spec:
        lines = [_norm(line).rstrip(" .,") for line in text.splitlines() if line.strip()]
        if lines != [_norm(line) for line in spec["lines"]]:
            return False, f"text is {text[:80]!r}"
    missing = [w for w in spec.get("has", []) if _norm(w) not in got]
    present = [w for w in spec.get("lacks", []) if _norm(w) in got]
    if missing or present:
        why = (f"missing {missing} " if missing else "") + (f"still has {present} " if present else "")
        return False, why + f"in {text[:80]!r}"
    return True, ""


def judge(task, state):
    """(right, note) for `task` from what run.py read off the PC.

    state keys, read only when the check needs them:
      text   the app's text now (Notepad), or None when it could not be read
      read   a function name -> file text or None, for files in the task's folder
      names  a function returning the folder's entries: names, with "/" after folders
      titles the titles of the bound app's visible windows now
      events the page's events, oldest first: {"kind", "name", "fields"}
    """
    kind, spec = task.check
    if kind == "text":
        return _text_rule(state.get("text"), spec)
    if kind == "file_text":
        return _text_rule(state["read"](spec["name"]), spec)
    if kind == "files":
        names = state["names"]()
        files = {n for n in names if not n.endswith("/")}
        dirs = {n[:-1] for n in names if n.endswith("/")}
        lost = [n for n in spec.get("exist", []) if n not in files]
        lost += [n + "/" for n in spec.get("dirs", []) if n not in dirs]
        kept = [n for n in spec.get("missing", []) if n in files or n in dirs]
        counts = {pat: len(fnmatch.filter(sorted(files), pat)) for pat in spec.get("count", {})}
        off = {p: c for p, c in counts.items() if c != spec["count"][p]}
        if lost or kept or off:
            return False, f"folder holds {sorted(names)[:12]}"
        return True, ""
    if kind == "title":
        titles = state.get("titles") or []
        want = _norm(spec["is"])
        ok = any(_norm(t) == want or _norm(t).startswith(want + " -") for t in titles)
        return ok, "" if ok else f"windows are {titles[:4]!r}"
    if kind == "page":
        return _page_rule(state.get("events") or [], spec)
    raise ValueError("unknown check " + kind)


def _page_rule(events, spec):
    clicks = [_norm(e.get("name", "")) for e in events if e.get("kind") == "click"]
    fields = events[-1].get("fields", {}) if events else {}
    for name in spec.get("clicked", []):
        if _norm(name) not in clicks:
            return False, f"{name} not clicked; clicks {clicks[:6]}"
    for name in spec.get("not_clicked", []):
        if _norm(name) in clicks:
            return False, f"{name} was clicked; clicks {clicks[:6]}"
    if "submitted" in spec:  # the form's last submit, with what it held then
        sent = [e.get("fields", {}) for e in events if e.get("kind") == "click" and e.get("name") == "submit"]
        for name, want in spec["submitted"].items():
            got = sent[-1].get(name) if sent else None
            if _norm(got or "") != _norm(want):
                return False, f"submitted {name} is {got!r}" if sent else "the form was not submitted"
    for name, want in spec.get("fields", {}).items():
        got = fields.get(name)
        if isinstance(want, bool) and got is not want:
            return False, f"{name} is {got!r}"
        if not isinstance(want, bool) and _norm(got or "") != _norm(want):
            return False, f"{name} is {got!r}"
    for name, want in spec.get("words", {}).items():  # every one of them, however the rest is put
        got = _norm(fields.get(name) or "")
        lost = [w for w in want if not re.search(rf"\b{re.escape(_norm(w))}\b", got)]
        if lost:
            return False, f"{name} is {got[:80]!r}, without {lost}"
    for name, want in spec.get("number", {}).items():  # the whole number: not part of a longer one
        if not re.search(rf"(?<!\d)(?<!\d[.,]){want}(\.0+)?(?!\d|[.,]\d)", str(fields.get(name) or "")):
            return False, f"{name} is {fields.get(name)!r}"
    return True, ""


def validate():
    """Problems with the table, as text; empty when it is sound. The tests call this."""
    problems = []
    ids = [t.id for t in TASKS]
    problems += [f"id {i} used twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for t in TASKS:
        if t.app not in APPS:
            problems.append(f"{t.id}: unknown app {t.app}")
        if t.mode not in MODES:
            problems.append(f"{t.id}: unknown mode {t.mode}")
        if not t.say or not all(s.strip() for s in t.say):
            problems.append(f"{t.id}: nothing to say")
        if t.check[0] not in CHECKS:
            problems.append(f"{t.id}: unknown check {t.check[0]}")
        if (t.app == "edge") != bool(t.page) or (t.page and t.page not in PAGES):
            problems.append(f"{t.id}: edge tasks need a page from PAGES, others none")
        if t.check[0] == "page" and t.app != "edge":
            problems.append(f"{t.id}: a page check needs edge")
        json.dumps(t.check)  # results store the check as JSON
    return problems
