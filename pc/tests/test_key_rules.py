"""What is decided about a service key before it is sent or saved
(pc/features/KeyRules.cs): built for .NET 8 with the scripted cases in
pc/check/keys/Program.cs and run here, with the service names App.cs has."""
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

PC = Path(__file__).resolve().parents[1]
DOTNET = os.environ.get("DOTNET") or shutil.which("dotnet") or "/opt/dotnet/dotnet"


@pytest.mark.skipif(not Path(DOTNET).exists(), reason="no dotnet")
def test_key_rules():
    app = (PC / "App.cs").read_text(encoding="utf-8")
    names = re.findall(r'"([^"]*)"', re.search(r"string\[\] Names = \{(.*?)\};", app).group(1))
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    out = PC.parent / ".tools" / "keys"
    build = subprocess.run([DOTNET, "build", str(PC / "check" / "keys" / "keys.csproj"), "-v", "q",
                            "--artifacts-path", str(out)], capture_output=True, text=True, env=env, timeout=300)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([DOTNET, str(out / "bin" / "keys" / "debug" / "KeyRules.dll"), *names],
                         capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    assert run.returncode == 0 and "checks passed" in run.stdout, run.stdout + run.stderr
