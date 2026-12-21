"""Verify external task inventory only. No decisions or scores enter training."""
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from references import load


def verify(site, miniwob):
    browser = load("standalone", site)
    html = browser["html"]
    assert len(html) == 130
    for product in ("sky", "free"):
        for mode in ("typed", "audio"):
            assert html.keys() == browser["runs"][product][mode].keys()
    for name, digest in html.items():
        data = (miniwob/"miniwob"/"html"/"miniwob"/(name+".html")).read_bytes()
        assert sha256(data).hexdigest() == digest, name
    desktop = load("mac-desktop", site)["runs"]
    tasks = sorted(desktop["skydive"])
    assert len(tasks) == 168 and tasks == sorted(desktop["freefall"])
    digest = sha256("\n".join(tasks).encode()).hexdigest()
    print(len(html), "MiniWoB++ pages verified", len(tasks), "paired macOSWorld IDs", digest)


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
