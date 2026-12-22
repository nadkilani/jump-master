"""The figures in a person's own update and in a watched report, without a window.

The rules of pc/features/UpdateInput.cs, UpdateExcel.cs, UpdateCombine.cs, UpdateFiles.cs,
ReportWatch.cs and their workbook reader are the app's own C# 5 source, built for .NET 8 with
the cases in pc/check/figures and run here. The windows around them, a running Excel and which
files may be opened are checked on Windows by the app's self-test."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

PC = Path(__file__).resolve().parents[1]
RULES = ["UpdateInput.cs", "UpdateExcel.cs", "UpdateCombine.cs", "UpdateFiles.cs", "ReportWatch.cs",
         "workspace/WorkbookAudit.cs"]


def test_figure_rules(tmp_path):
    dotnet = os.environ.get("DOTNET") or shutil.which("dotnet")
    if not dotnet and Path("/opt/dotnet/dotnet").exists():
        dotnet = "/opt/dotnet/dotnet"
    if not dotnet:
        pytest.skip("requires the .NET SDK")
    rules = tmp_path / "rules"
    rules.mkdir()
    for name in RULES:
        source = PC / "features" / name
        # The window code starts at this line and runs to the end of the file.
        text = source.read_text(encoding="utf-8").split("\npartial class Desktop")[0]
        (rules / source.name).write_text(text, encoding="utf-8")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", NuGetAudit="false")
    build = subprocess.run([dotnet, "build", str(PC / "check/figures/figures.csproj"), "-v", "q", f"-p:Rules={rules}",
                            "--artifacts-path", str(tmp_path / "out")], capture_output=True, text=True, env=env, timeout=300)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([dotnet, str(tmp_path / "out/bin/figures/debug/FigureRules.dll")],
                         capture_output=True, encoding="utf-8", env=env, timeout=120)
    assert run.returncode == 0 and "checks passed" in run.stdout, run.stdout + run.stderr
