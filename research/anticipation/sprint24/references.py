"""Calculate five independent product reference numbers from pinned public evidence."""
from pathlib import Path
import hashlib
import json
import sys

REV = "382df0aac477a8034944b4cdcee4f6cedb93aea2"
HASH = {
    "standalone": "256ee439b13f4f302172397fcce932dc955a5eb4373964b626fa4dc51fe93c03",
    "mac-desktop": "af9f4cd9e02fe61f16b403bd25b1539bd447129b6e70f7c773ac3eb98b697373",
    "actions": "fae07405dff5a330765bf34671718489b925b617c7f92f1649d4f50b137fe4c0",
}


def load(name, root=None):
    data = (Path(root if root is not None else sys.argv[1]) / "results" / (name+".json")).read_bytes()
    if hashlib.sha256(data).hexdigest() != HASH[name]:
        raise ValueError("Evidence differs from pinned ActTempo report")
    return json.loads(data)


def score(name, flags):
    flags = list(flags)
    print(f"{name}: {sum(flags)}/{len(flags)} = {100*sum(flags)/len(flags):.2f}%")


if __name__ == "__main__":
    browser = load("standalone")
    for arm in ("typed", "audio"):
        assert browser["profiles"]["sky"][arm]["build"] == "1002552"
        score("MiniWoB++ "+arm, (r["result"]["done"] and r["result"]["raw"] == 1
                                for r in browser["runs"]["sky"][arm].values()))
    mac = load("mac-desktop")["runs"]["skydive"]
    score("macOSWorld full credit", (r["score"] == 100 for r in mac.values()))
    actions = load("actions")["outcomes"]
    for kind in ("barge_in", "backchannel"):
        score("Cekura "+kind, (r["skydive"] for r in actions.values() if r["kind"] == kind))
