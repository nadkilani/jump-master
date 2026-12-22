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


@needs_pwsh
@pytest.mark.parametrize("today,stops", [("2030-09-30", False), ("2030-10-01", True)])
def test_the_engine_build_stops_once_its_python_is_out_of_support(tmp_path, today, stops):
    check = ENGINE[ENGINE.index("$python=") : ENGINE.index("if (Test-Path")]
    done = pwsh(f"function Get-Date {{ [datetime]'{today}' }}\n{check}\nWrite-Output 'goes on'", tmp_path)
    assert ("goes on" in done.stdout) is not stops, done.stderr
    assert (done.returncode != 0) is stops
    assert ("is out of support" in done.stderr) is stops


@needs_pwsh
@pytest.mark.parametrize("today,warns", [("2027-10-04", False), ("2027-10-05", True)])
def test_the_engine_build_warns_once_windows_builds_of_its_python_end(tmp_path, today, warns):
    check = ENGINE[ENGINE.index("$python=") : ENGINE.index("if (Test-Path")]
    done = pwsh(f"function Get-Date {{ [datetime]'{today}' }}\n{check}\nWrite-Output 'goes on'", tmp_path)
    assert done.returncode == 0 and "goes on" in done.stdout, done.stderr
    assert ("last Windows build" in done.stdout + done.stderr) is warns


def test_the_engine_and_the_msi_bundle_the_same_python():
    """The two builds share scripts/brain-lock-windows.txt. A stale python3XX._pth name would leave
    the runtime on python.org's own path file, without site-packages."""
    version = re.search(r"\$python='([\d.]+)'", ENGINE).group(1)
    sha = re.search(r"\$pythonHash='([0-9A-F]{64})'", ENGINE).group(1)
    minor = ".".join(version.split(".")[:2])
    assert set(re.findall(r"python(3\d\d)\b", ENGINE)) == {minor.replace(".", "")}
    assert f"'--python-version','{minor}'" in ENGINE
    msi = (ROOT / "clients/windows/packaging/build-msi.ps1").read_text(encoding="utf-8")
    assert f'$PythonVersion = "{version}"' in msi and f'$PythonSha256 = "{sha.lower()}"' in msi


def test_the_release_notes_state_the_bundled_python():
    version = re.search(r"\$python='([\d.]+)'", ENGINE).group(1)
    ends = re.search(r"\$pythonEnds='(\d{4})-\d\d-\d\d'", ENGINE).group(1)
    notes = (ROOT / "pc" / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert f"Python {version}" in notes and f"October {ends}" in notes
