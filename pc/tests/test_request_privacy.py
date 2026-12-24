"""What protects the person goes with every request to a worker. The app is Windows only, so this reads its source: a new
request field, or a new place that builds a request, fails here until somebody says what it does about these."""
from pathlib import Path
import re

from freefall_pc.features import mail_answers

PC = Path(__file__).resolve().parents[1]
SOURCES = {p.name: p.read_text(encoding="utf-8-sig") for p in [*PC.glob("*.cs"), *(PC / "features").rglob("*.cs")]}
# The hidden apps and websites, and the limits on time and use.
PROTECTS = {"exclude_apps", "exclude_sites", "time_limit", "usage_budget"}
# What features add to an ordinary task and reading the mail list leaves out: each would send more or do more than read,
# and none of them keeps anything back.
NOT_WITH_MAIL = {"app_notes", "avoid_toolbar", "barge", "check_file", "decider", "decider_key", "display", "fill_form", "guide_act",
                 "handoff", "live_key", "live_routines", "marks", "open_allowed", "pace", "playbook_role", "pointer_url", "routine",
                 "screen_dates", "screen_table", "video_search"}


def names(text, start):
    return set(re.findall(r'"(\w+)"', text.partition(start)[2].partition("}")[0]))


def test_a_feature_field_reaches_the_mail_request_or_is_left_out_on_purpose():
    kept = names(SOURCES["MailAnswers.cs"], " MailFieldNames={")
    added = set()
    for text in SOURCES.values():
        if "AddRequestFields(" in text and "void AddRequestFields(" not in text:
            added |= set(re.findall(r'\b(?:request|fields)\["(\w+)"\]=', text))
    assert PROTECTS <= added, "the pattern above no longer finds the fields"
    assert PROTECTS <= kept <= mail_answers.FIELDS
    assert not added - kept - NOT_WITH_MAIL, "say whether reading the mail list keeps this field"


def test_every_place_that_builds_a_request_is_known():
    """App.cs takes every feature's fields. A desk and a chosen file show nothing of the screen, so there the hidden apps
    and websites do not apply, but the limit on use does. The two key tests send a fixed sentence."""
    builds = {name for name, text in SOURCES.items() if re.search(r'\{\{"vendor",Vendors\[', text)}
    assert builds == {"App.cs", "Desks.cs", "OwnWorker.cs", "SetupCheck.cs", "FirstKey.cs"}
    assert "foreach(var fill in requestHooks)fill(plan,fields);" in SOURCES["App.cs"]
    assert '"usage_budget"' in SOURCES["Desks.cs"] and '"usage_budget"' in SOURCES["OwnWorker.cs"]


def test_a_job_on_a_chosen_file_goes_through_request_privacy():
    """These jobs start before Run (App.cs) reaches its checks, so what decides whether their worker may start asks the same one."""
    asks = SOURCES["OwnWorker.cs"].partition("string OwnProblem(int vendor,string sent){")[2].partition("UsageMeasure();")[0]
    assert "string held=PrivateWords(vendor,sent);" in asks and "PrivateTask" not in asks and "if(held!=null)return held;" in asks
    jobs = {name: text for name, text in SOURCES.items() if "await OwnWork(" in text}
    assert set(jobs) == {"FileDates.cs", "FileNames.cs", "FileTable.cs", "Slides.cs"}
    for name, text in jobs.items():
        assert re.search(r"=OwnProblem\(v,(task|\"\")\);", text), name   # before a file or a folder is opened
        # The words are judged when they are sent, and only then: names and receipts send none of them.
        assert ('{"ask",' in text) is ("OwnProblem(v,task)" in text), name


def test_a_dropped_file_goes_only_to_the_service_its_window_names():
    drop = SOURCES["FileDrop.cs"].partition("void DropShow(")[2].partition("void DropGive(")[0]
    assert 'Names[named]+" gets its first pages' in drop
    check = re.search(r'if\(OwnMoved\(named,at\)!=null\)Add\("Issue",[^;]*;\s*else DropGive\(file,words\);', drop)
    assert check and drop.count("DropGive(") == 1


def test_files_to_name_go_only_to_the_address_their_window_named():
    own, files = SOURCES["OwnWorker.cs"], SOURCES["FileNames.cs"]
    assert "return vendor!=cfg.Vendor || address!=AddressFor(vendor)?" in own
    assert "nameVendor=cfg.Vendor;nameAddress=AddressFor(nameVendor);" in files.partition("void NamesShow(")[2].partition("view.Show();")[0]
    assert "string not=OwnMoved(nameVendor,nameAddress)??" in files.partition("async Task NamesRead(){")[2].partition("await OwnWork(")[0]


def test_every_start_of_a_desk_judges_the_words_it_sends():
    desks = SOURCES["Desks.cs"]
    ready = desks.partition("string DeskReady(params string[] typed){")[2]
    assert ready.lstrip().startswith("string held=DeskPrivate(typed);")
    calls = re.findall(r"DeskReady\(([^()\"]*)\)", desks + SOURCES["WebSearch.cs"])
    assert sorted(calls) == sorted(["params string[] typed", "task,deskLines.Text,deskColumns.Text", "goal", "d.Task", "", "",
                                    "sentence", "task,deskLines.Text,deskColumns.Text"])   # the two empty ones are the self-test's
    answer = desks.partition("void DeskAnswer(Desk d){")[2]
    assert answer.index("DeskPrivate(text)") < answer.index("DeskSend(")
