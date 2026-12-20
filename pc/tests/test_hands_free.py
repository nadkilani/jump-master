"""Hands-free sessions (#3), directed speech (#4) and preparation while speaking (#5).

The decisions live in pc/features/HandsFreeRules.cs, plain C# with no window or
microphone. test_rules_run builds that file with the scripted cases in
pc/check/voice/Program.cs for .NET 8 and runs them here: utterances and their
classification, stop and mute in every session state, no phrase approving
anything, and a timed correction against slow local lookups.

What needs Windows runs in Check_HandsFree (pc/features/HandsFreeChecks.cs) in
the --check self-test. The source checks below hold the properties no test on
Linux can drive: microphone audio is never written or sent, and the hands-free
code has no path to an approval, a resume or the worker's control pipe."""
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

PC = Path(__file__).resolve().parents[1]
ROOT = PC.parent
HANDS_FREE = [PC / "HandsFree.cs", PC / "Preparation.cs", PC / "Playback.cs", PC / "features" / "HandsFreeRules.cs"]


def dotnet():
    found = os.environ.get("DOTNET") or shutil.which("dotnet")
    if not found and Path("/opt/dotnet/dotnet").exists():
        found = "/opt/dotnet/dotnet"
    return found


def source(path):
    """C# without comments, so a remark cannot hide or fake a call."""
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def method(text, name):
    """The body of the first method called name (braces balanced)."""
    m = re.search(r"\b" + re.escape(name) + r"\([^)]*\)\s*\{", text)
    assert m, name
    depth, i = 1, m.end()
    while depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[m.end():i - 1]


def live_code(path):
    """The source without the self-tests (CheckLive, CheckPreview), which speak synthetic
    phrases into memory streams and write the timing file."""
    text = source(path)
    for name in ("CheckLive", "CheckPreview"):
        if re.search(r"\b" + name + r"\(\)\s*\{", text):
            text = text.replace(method(text, name), "")
    return text


def test_rules_run():
    exe = dotnet()
    if not exe:
        pytest.skip("no dotnet")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    out = ROOT / ".tools" / "voice"
    build = subprocess.run([exe, "build", str(PC / "check" / "voice" / "voice.csproj"), "-v", "q", "--artifacts-path", str(out)],
                           capture_output=True, text=True, env=env, timeout=300)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([exe, str(out / "bin" / "voice" / "debug" / "VoiceRules.dll")], capture_output=True, text=True, env=env, timeout=60)
    assert run.returncode == 0 and "checks passed" in run.stdout, run.stdout + run.stderr


def test_no_microphone_audio_is_written_or_sent():
    banned = re.compile(r"SetOutputToWave|RecognizedAudio|\.Audio\b|WriteToWaveStream|GetAudioForWordRange|WaveRecorder|"
                        r"HttpClient|WebRequest|WebClient|Socket|\bSend\(|requestHooks|\bFile\.|FileStream|StreamWriter")
    for path in HANDS_FREE:
        for hit in banned.finditer(live_code(path)):
            raise AssertionError(f"{path.name}: {hit.group(0)}")
    # The two timing files hold numbers only, and only the self-tests write them.
    hands_free = source(PC / "HandsFree.cs") + source(PC / "Preparation.cs")
    for m in re.finditer(r"File\.\w+\(\"live-check\.txt\",([^;]*)\);", hands_free):
        assert not re.search(r"words|Text|request|name|body", m.group(1)), m.group(0)
    # The recognizer reads the default microphone into memory; nothing else opens an input.
    assert source(PC / "HandsFree.cs").count("SetInputToDefaultAudioDevice") == 1


def test_no_spoken_path_to_an_approval_or_a_resume():
    for path in HANDS_FREE:
        text = source(path)
        for banned in ("Decide(true", "Decide(allow", "DialogResult=true", "PauseOrResume", "Run(true", ".review("):
            assert banned not in text, f"{path.name}: {banned}"
    # A partial result can stop, or prepare a local preview; it never fills or runs a request.
    hands_free = source(PC / "HandsFree.cs") + source(PC / "Preparation.cs")
    for name in ("HearPartial", "Prepare", "LocateName"):
        body = method(hands_free, name)
        for banned in (r"(?<![.\w])Run\(", r"Prompt\.Text=", r"\bSend\(", r"\bDispatch\(", r"\bHear\("):
            assert not re.search(banned, body), f"{name}: {banned}"


def test_mute_and_end_close_the_microphone():
    text = source(PC / "HandsFree.cs")
    assert "CloseStream()" in method(text, "ToggleMute") and "CloseStream()" in method(text, "Disconnect")
    close = method(text, "CloseStream")
    assert "RecognizeAsyncCancel" in close and ".Dispose()" in close and "stream=null" in close
    # Opening refuses unless the session is on and unmuted, and every event from an old
    # recognizer is dropped (stream==s), so a closed one cannot feed the session.
    assert re.search(r"if\(!live \|\| muted \|\| stream!=null\)return;", method(text, "OpenStream"))
    for event in ("SpeechDetected", "SpeechHypothesized", "SpeechRecognitionRejected", "SpeechRecognized", "RecognizeCompleted"):
        assert re.search(event + r"\+=\(s,e\)=>win\.Dispatcher\.BeginInvoke\(new Action\((?:async )?delegate\{\s*if\(stream==s", text), event
    # The companion's signal colour follows the recognizer, not a flag.
    assert "bool on=Busy || stream!=null;" in method(text, "LiveControls")


def test_the_self_test_drives_the_session():
    text = source(PC / "features" / "HandsFreeChecks.cs")
    assert "async Task Check_HandsFree()" in text
    for needed in ("ReviewAction(", "HearPartial(", "quietAfter=DateTime.UtcNow.AddSeconds", "SessionSwitchReason.SessionLock",
                   "PowerModes.Suspend", "ToggleLive()", "HideCompanion()", "CheckPreview()", "expires=DateTime.UtcNow.AddMilliseconds(-1)"):
        assert needed in text, needed


def test_spoken_stop_closes_only_the_watch_open_when_the_phrase_began():
    text = source(PC / "HandsFree.cs")
    hear = method(text, "Hear")
    # The watch is noted when speech starts and read once per final result.
    assert "phraseWatch=watchWindow;" in re.search(r"SpeechDetected\+=[^\n]*\n[^\n]*", text).group(0)
    assert "var watch=phraseWatch;phraseWatch=null;" in hear
    assert "watching=watch!=null && watchWindow==watch" in hear
    # Stop watching is decided after Classify and Decide, and returns before the switch that
    # could submit a request, answer a task or start Live. It only closes the watch.
    stops = re.search(r"if\(Spoken\.StopsWatch\(heard,request,local,watching\)\)\{([^}]*)\}", hear)
    assert stops and stops.group(1) == "CloseWatch();return;"
    assert hear.index("Spoken.Decide(") < stops.start() < hear.index("switch(heard)")
    assert "bool local=cfg.Vendor==7" in hear
    # The session stop closes the same watch after ending the session, never another one.
    assert re.search(
        r"Disconnect\(\"\"\);\s*if\(Spoken\.EndsWatch\(heard,words,local,watching\) && watchWindow==watch\)CloseWatch\(\);",
        hear,
    )
    # Nothing else in the hands-free code closes a watch, and a partial never does.
    assert text.count("CloseWatch()") == 2
    assert "CloseWatch" not in method(text, "HearPartial") and "phraseWatch" not in method(text, "HearPartial")
    assert "CloseWatch" not in source(PC / "Preparation.cs")
