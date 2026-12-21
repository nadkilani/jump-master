"""Retrain and check frozen reports without modifying the original evidence."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent


def verify():
    with TemporaryDirectory(dir=ROOT) as temp:
        base = Path(temp)
        for folder in ("event", "timing", "joint", "browser"):
            (base / folder).mkdir()
            for p in (ROOT / folder).iterdir():
                if p.suffix in {".py", ".csv"} or p.name in {"labels.json", "features.json", "context.json", "sun.json"}:
                    shutil.copyfile(p, base / folder / p.name)
        for folder, script, output in [
            ("event","forecast","results.json"), ("event","stress","stress.json"),
            ("timing","evaluate","results.txt"), ("joint","forecast","results.txt"),
            ("joint","adapt","adaptation.txt"), ("joint","measured","measured.txt"),
            ("browser","evaluate","results.txt"),
            ("browser","followup","followup.txt"),
        ]:
            cwd = base / folder
            actual = subprocess.check_output([sys.executable, script+".py"], cwd=cwd,
                env=dict(os.environ,OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1"))
            result = (cwd/output).read_text() if output.endswith(".json") else actual.decode()
            if result.splitlines() != (ROOT/folder/output).read_text().splitlines():
                raise RuntimeError(f"Report mismatch in {folder}/{output}")
            print(f"Matched {folder}/{output}",flush=True)


if __name__ == "__main__":
    verify()
