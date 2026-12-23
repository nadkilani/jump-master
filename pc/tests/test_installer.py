"""The MSI description: what the last page does. The package itself is built and installed on Windows (pc/msi_check.ps1)."""
import shutil
import subprocess
import sys
from pathlib import Path
from xml.etree.ElementTree import parse

ROOT = Path(__file__).resolve().parents[2]
NS = "{http://schemas.microsoft.com/wix/2006/wi}"


def test_finish_opens_the_app(tmp_path):
    (tmp_path / "pc").mkdir()
    (tmp_path / ".tools").mkdir()
    for name in ("pc/installer.py", "pc/VERSION", "LICENSE"):
        shutil.copy(ROOT / name, tmp_path / name)
    stage = tmp_path / "dist" / "JumpMaster"
    (stage / "runtime").mkdir(parents=True)
    for name in ("JumpMaster.exe", "freefall-windows.exe", "runtime/python.exe"):
        (stage / name).write_bytes(b"x")
    subprocess.run([sys.executable, str(tmp_path / "pc" / "installer.py")], check=True)

    product = parse(tmp_path / ".tools" / "pc.wxs").getroot().find(NS + "Product")
    files = {f.get("Id"): f.get("Name") for f in product.iter(NS + "File")}
    action = product.find(NS + "CustomAction")
    assert files[action.get("FileKey")] == "JumpMaster.exe"
    assert action.get("Return") == "asyncNoWait"  # the installer does not wait for the app to close
    page = product.find(NS + "UI")
    assert page.find(NS + "UIRef").get("Id") == "WixUI_Minimal"
    press = page.find(NS + "Publish")
    assert (press.get("Dialog"), press.get("Control"), press.get("Value")) == ("ExitDialog", "Finish", action.get("Id"))
    assert press.text == "NOT Installed"  # not after an uninstall or a repair
    said = {p.get("Id"): p.get("Value") for p in product.iter(NS + "Property")}
    assert said["WIXUI_EXITDIALOGOPTIONALTEXT"].startswith("Finish opens Jump Master.")
