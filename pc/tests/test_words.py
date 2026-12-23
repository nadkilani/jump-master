"""Interface words follow pc/DESIGN.md sections 2 and 4: sentence case, no em
dashes, no exclamation marks, no ellipses for mood, none of the banned words,
and one word per thing.

Strings are collected from C# string literals in pc/**/*.cs, the text
attributes of pc/Main.xaml, and the messages the Python worker reports to the
UI (pc/bridge.py and pc/freefall_pc). Code-like literals (paths, identifiers,
keys, font names) are skipped; see `prose`."""
import ast
from pathlib import Path
import re
import xml.etree.ElementTree as ET

PC = Path(__file__).resolve().parents[1]

# Words that keep their capital inside a sentence. Keep this short and say why.
PROPER = {
    "Boston", "Lisbon", "Seattle",  # places in the ready-made tasks (features/DeskSheet.cs)
    # Microsoft Office apps the workspace tools and the mail list (features/MailAnswers.cs) name
    "Excel", "Word", "PowerPoint", "Outlook",
    # Days and two cities in the sample text the workspace and Due this week self-checks search
    "Tuesday", "Thursday", "Friday", "Austin", "Portland",
    # The product, Jump Master, and the platform
    "Jump", "Master", "PC", "Windows",
    # File formats offered in save dialogs
    "Markdown",
    # Model services (Names in App.cs) and the model the approval example names
    "OpenAI", "Anthropic", "Google", "Gemini", "OpenRouter", "Ollama", "LM", "Studio",
    # Model services added with #38 and #19, the Claude model family and the Dexter pointer server (#20)
    "DeepSeek", "Vercel", "Gateway", "ChatGPT", "Codex", "Claude", "Dexter", "Decisions",
    # Key names, as printed on the keyboard
    "Ctrl", "Alt", "Shift", "Space", "Enter", "Esc", "Tab", "D", "V", "F",
    # Names of things on screen that a sentence refers to: the Stop button, the Settings page,
    # and the three mode names (kept until Nad picks new ones, DESIGN.md section 9)
    "Stop", "Settings", "Guide", "Background",
    # Live mode and Drive mode, the original's names
    "Live", "Drive",
    "I",
    # A language: hands-free needs Windows English speech recognition (HandsFree.cs)
    "English",
    # The fixture control name in the hands-free self-test's synthetic phrases (Preparation.cs)
    "Export",
    # The Local commands model choice (Names in App.cs), and the practice window's Add star
    # button, which the practice launcher's first task names (features/PracticeLauncher.cs)
    "Local", "Add",
    # The app and the Windows folder that requests on the home screen name (features/ExampleRules.cs)
    "Notepad", "Downloads",
    # The course site whose calendar link Due this week reads, and the menu and the button on it
    "Canvas", "Calendar", "Feed",
    # The browsers a desk can run in (features/Desks.cs)
    "Microsoft", "Edge", "Chrome",
}
BANNED = re.compile(r"\b(?:ai-powered|smart|magic|seamless(?:ly)?|insights?|supercharge|unlock)\b", re.I)
# One word per thing (DESIGN.md section 4): the words on the left of its table, not these.
NOT_OUR_WORDS = re.compile(r"\b(?:API key|vision model|floating assistant|session activity|transcript)\b", re.I)


def csharp_literals(text):
    """String literals of a C# source, skipping comments and char literals."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            i = text.find("\n", i)
            i = n if i < 0 else i
        elif text.startswith("/*", i):
            i = text.find("*/", i) + 2
        elif c == "'":
            j = i + 1
            while text[j] != "'":
                j += 2 if text[j] == "\\" else 1
            i = j + 1
        elif text.startswith('@"', i):
            j, s = i + 2, []
            while True:
                if text.startswith('""', j):
                    s.append('"')
                    j += 2
                elif text[j] == '"':
                    break
                else:
                    s.append(text[j])
                    j += 1
            out.append("".join(s))
            i = j + 1
        elif c == '"':
            j, s = i + 1, []
            while text[j] != '"':
                if text[j] == "\\":
                    s.append({"n": "\n", "t": "\t", "u": ""}.get(text[j + 1], text[j + 1]))
                    if text[j + 1] == "u":
                        s[-1] = chr(int(text[j + 2:j + 6], 16))
                        j += 4
                    j += 2
                else:
                    s.append(text[j])
                    j += 1
            out.append("".join(s))
            i = j + 1
        else:
            i += 1
    return out


def xaml_strings(path):
    out = []
    for node in ET.parse(path).iter():
        for key, value in node.attrib.items():
            name = key.split("}")[-1]
            if name in {"Text", "Content", "ToolTip", "Title", "AutomationProperties.Name"} and not value.startswith("{"):
                out.append(value)
    return out


def python_strings(path):
    """Messages the worker reports: report(kind, text), ctx.emit(kind, text), ValueError(text)."""
    out = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        args = node.args[1:] if name in {"report", "emit"} else node.args if name in {"ValueError", "TimeoutError"} else []
        for arg in args:
            out += [c.value for c in ast.walk(arg) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
    return out


def collected():
    found = []
    for path in sorted(PC.rglob("*.cs")):
        rel = path.relative_to(PC)
        if rel.parts[0] == "check" or path.name == "Theme.cs":  # Theme.cs holds token values, not words
            continue
        found += [(rel.as_posix(), s) for s in csharp_literals(path.read_text(encoding="utf-8"))]
    found += [("Main.xaml", s) for s in xaml_strings(PC / "Main.xaml")]
    for path in sorted([PC / "bridge.py", *(PC / "freefall_pc").rglob("*.py")]):
        found += [(path.relative_to(PC).as_posix(), s) for s in python_strings(path)]
    return found


def prose(s):
    """A string a person reads: words with letters, not a path, key, identifier or format."""
    if not re.search(r"[A-Za-z]", s) or re.search(r"[\\{}<>=_]|^-|\.(?:exe|py|lnk|dll|dat)\b|^[a-z]+:", s):
        return False
    if " " not in s.strip() and re.search(r"[A-Za-z]\.[A-Za-z]", s):  # WScript.Shell, Main.xaml
        return False
    return " " in s.strip() or s[:1].isupper()


def sentence_case_problems(s):
    problems = []
    for sentence in re.split(r"(?<=[.?:;])\s+|\n+|\s·\s|\(|\)", s):
        words = re.findall(r"[A-Za-z][\w'-]*", sentence)
        for w in words[1:]:
            if w[0].isupper() and w not in PROPER and not w.isupper():
                problems.append(w)
    return problems


def test_words_follow_the_design_file():
    bad = []
    for where, s in collected():
        if "\u2014" in s:
            bad.append((where, s, "em dash"))
        if not prose(s):
            continue
        if "!" in s:
            bad.append((where, s, "exclamation mark"))
        if re.search(r"[A-Za-z].*(?:\u2026|\.\.\.)", s):
            bad.append((where, s, "ellipsis"))
        if BANNED.search(s):
            bad.append((where, s, "banned word " + BANNED.search(s)[0]))
        if NOT_OUR_WORDS.search(s):
            bad.append((where, s, "say it the DESIGN.md way: " + NOT_OUR_WORDS.search(s)[0]))
        caps = sentence_case_problems(s)
        if caps:
            bad.append((where, s, "title case: " + ", ".join(caps)))
    assert not bad, "\n".join(f"{w}: {s!r}: {why}" for w, s, why in bad)


def test_the_lint_catches_what_it_should():
    assert sentence_case_problems("Open Companion") == ["Companion"]
    assert sentence_case_problems("Share and act in notepad") == []
    assert sentence_case_problems("Press Esc twice or use Stop.") == []
    assert prose("Start Live") and prose("Stop") and not prose("JumpMaster.exe") and not prose("-I -B bridge.py") and not prose("WScript.Shell")
    assert not prose(r"Software\Microsoft\Windows") and not prose("{op}")
    assert BANNED.search("A smart assistant") and not BANNED.search("smartphone")
    assert csharp_literals('x="a \\"b\\"";// "c"\nc=\'"\';y=@"d""e";') == ['a "b"', 'd"e']
    assert "The task timed out." in [s for _, s in collected()]
    assert "Start Live" in [s for _, s in collected()]
