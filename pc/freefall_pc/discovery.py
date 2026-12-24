"""Read-only search of the selected app's current accessibility table."""
from collections import Counter
import re

from freefall.instant import name_key, without_ending

# Windows maps the UI Automation name to title and help text to label.
# Never read edit values, document content, rows or automation ids.
FIELDS = ("title", "label", "placeholder")
ROLES = {"button", "link", "tab", "menuitem", "checkbox", "radio", "combobox", "slider", "field"}
LIMIT = 5
PICKER_LIMIT = 50


def available(el):
    return (el.get("enabled", True) is True and not el.get("secure")
            and type(el.get("n")) is int and el["n"] > 0
            and el.get("role") not in {"text", "password", "secure", "image"})


def names(el):
    return {v.strip().casefold() for field in FIELDS
            if isinstance(v := el.get(field), str) and v.strip()}


def called(name, elements):
    """The controls that can be used and have exactly this name. "Font..." is not "Font"."""
    return [el for el in elements if available(el) and name_key(name).casefold() in map(name_key, names(el))]


def discover(text, elements):
    command = without_ending(text).removesuffix("...")
    if not command.isprintable() or len(command) > 200:
        return None
    match = re.fullmatch(r"(?:list controls|find controls (.+))", command, re.I)
    if not match:
        return None
    query = (match[1] or "").strip().casefold()
    return ranked_controls(elements, query)


def suggestion_rank(query, label):
    if query == label:
        return 0
    if label.startswith(query):
        return 1
    if query in label:
        return 2
    words = label.split()
    if all(any(word.startswith(part) for word in words) for part in query.split()):
        return 3
    # One typo, including a transposition. Never used to resolve an action.
    if min(len(query), len(label)) >= 4 and abs(len(query) - len(label)) <= 1:
        a, b = sorted((query, label), key=len)
        i = next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), len(a))
        if len(a) != len(b):
            if a[i:] == b[i+1:]:
                return 4
        elif a[i+1:] == b[i+1:] or a[i:i+2][::-1] + a[i+2:] == b[i:]:
            return 4
    return None


def suggest(name, elements):
    query = re.sub(r"^(?:the |a )| (?:button|checkbox|tab|link)$", "", name.casefold()).strip()
    if len(query) < 2 or len(query) > 48:
        return []
    return ranked_controls(elements, query, suggestions=True)


def ranked_controls(elements, query, suggestions=False):
    controls = [el for el in elements if available(el)]
    # Uniqueness has to hold across all aliases, even on roles we don't list.
    counts = Counter(name for el in controls for name in names(el))
    matches = []
    for el in controls:
        if el.get("role") not in ROLES:
            continue
        best, rank = None, 99
        for field in FIELDS:
            value = el.get(field)
            if not isinstance(value, str):
                continue
            name = value.strip()
            # Match WPF string.Length so a dropped emoji never shifts the numbers.
            if (not name or not name.isprintable() or len(name.encode("utf-16-le")) > 96
                    or name.endswith((".", "!", "?")) or counts[name.casefold()] != 1):
                continue
            label = name.casefold()
            score = (suggestion_rank(query, label) if suggestions else
                     0 if label == query else 1 if query in label else None)
            if score is not None and score < rank:
                best, rank = name, score
        if best is not None:
            matches.append((rank, (el["n"], best, el["role"])))
    matches.sort(key=lambda item: item[0])
    return [item for _, item in matches]


def guide_script(matches, mode):
    # Control names are untrusted. Only integer table references and our
    # own captions cross the command parser. The picker gets labels as data.
    lines = []
    if mode == "guide":
        for i, (n, _, _) in enumerate(matches[:LIMIT], 1):
            lines.append(f'point #{n} "{i}"')
    if not matches:
        lines.append('say "No unique controls matched. Try list controls."')
    elif len(matches) > LIMIT:
        lines.append('say "Showing the first five matches. Use the next page to see more."')
    else:
        lines.append('say "Use show me followed by a name from the list."')
    return "\n".join(lines) + '\ndone "Control search finished"\n'
