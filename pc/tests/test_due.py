"""What is due, read from a calendar link: the reader (pc/features/CalendarFeed.cs) built for
.NET 8 with the scripted cases in pc/check/due/Program.cs and run here."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

PC = Path(__file__).resolve().parents[1]
DOTNET = os.environ.get("DOTNET") or shutil.which("dotnet") or "/opt/dotnet/dotnet"


@pytest.mark.skipif(not Path(DOTNET).exists(), reason="no dotnet")
def test_calendar_feed():
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    out = PC.parent / ".tools" / "due"
    build = subprocess.run([DOTNET, "build", str(PC / "check" / "due" / "due.csproj"), "-v", "q",
                            "--artifacts-path", str(out)], capture_output=True, text=True, env=env, timeout=300)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([DOTNET, str(out / "bin" / "due" / "debug" / "DueFeed.dll")],
                         capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    assert run.returncode == 0 and "checks passed" in run.stdout, run.stdout + run.stderr
