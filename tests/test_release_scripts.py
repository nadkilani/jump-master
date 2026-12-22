"""pc/release.ps1 and pc/engine.ps1: what a release signs, and when the bundled Python is
too old to build with. The parts that need PowerShell 7 run where it is installed, as on
the Windows CI runner."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELEASE = (ROOT / "pc" / "release.ps1").read_text(encoding="utf-8")
ENGINE = (ROOT / "pc" / "engine.ps1").read_text(encoding="utf-8")
needs_pwsh = pytest.mark.skipif(not shutil.which("pwsh"), reason="needs PowerShell 7")


def pwsh(script, folder):
    path = folder / "script.ps1"
    path.write_text(script, encoding="utf-8")
    return subprocess.run(["pwsh", "-NoProfile", "-File", str(path)], capture_output=True, text=True, timeout=120)


def test_every_exe_the_build_makes_is_signed():
    ui = (ROOT / "pc" / "ui.ps1").read_text(encoding="utf-8")
    made = set(re.findall(r'(?:/out:\$stage\\|\$output=")([\w-]+\.exe)', ui))
    made |= set(re.findall(r"Copy-Item \S*?([\w-]+\.exe) \$base", ENGINE))
    made -= {"JumpMasterPreview.exe", "JumpMasterDesktopPreview.exe"}  # preview builds, never released
    signed = re.search(r"\$binaries=@\((.*)\)", RELEASE).group(1)
    assert len(made) >= 3 and made == set(re.findall(r"'([^']+)'", signed))


@needs_pwsh
def test_the_release_checks_every_exe_but_the_bundled_pythons(tmp_path):
    for name in ("Jump Master/JumpMaster.exe", "Jump Master/new.exe", "Jump Master/runtime/python.exe", "a.dll"):
        (tmp_path / "msi" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "msi" / name).write_bytes(b"")
    function = re.search(r"(?ms)^function Get-OwnExe.*?^}", RELEASE).group(0)
    done = pwsh(f"{function}\nGet-OwnExe '{tmp_path / 'msi'}' | ForEach-Object Name", tmp_path)
    assert sorted(done.stdout.split()) == ["JumpMaster.exe", "new.exe"], done.stderr
