"""Generate stable per-user MSI components for the staged portable tree."""
import sys
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid5
from xml.etree.ElementTree import Element, SubElement as add, ElementTree

root = Path(__file__).resolve().parent.parent
stage = (Path(sys.argv[1]) if len(sys.argv)>1 else root / "dist") / "JumpMaster"
# Keep the Freefall PC upgrade family. Components now live under a different path.
upgrade = UUID("c2145f4b-62b7-4632-a697-0ede65f0ece5")
def identifier(path, prefix):
    return prefix + sha256(str(path.relative_to(stage)).lower().encode()).hexdigest()[:28]

wix = Element("Wix", xmlns="http://schemas.microsoft.com/wix/2006/wi")
version = (root / "pc" / "VERSION").read_text(encoding="ascii").strip()
product = add(wix,"Product",Id="*",Name="Jump Master",Language="1033",Version=version,
              Manufacturer="Jump Master",UpgradeCode=str(upgrade))
add(product,"Package", InstallerVersion="500", Compressed="yes", InstallScope="perUser", InstallPrivileges="limited",Platform="x64")
add(product,"MajorUpgrade",DowngradeErrorMessage="A newer Jump Master is installed.")
add(product,"MediaTemplate",EmbedCab="yes",CompressionLevel="medium")

add(product,"Icon",Id="MainIcon.exe",SourceFile=str(stage/"JumpMaster.exe"))
add(product,"Property",Id="ARPPRODUCTICON",Value="MainIcon.exe")
target=add(product,"Directory",Id="TARGETDIR",Name="SourceDir")
local=add(target,"Directory",Id="LocalAppDataFolder")
install=add(local,"Directory",Id="INSTALLDIR",Name="Jump Master")
add(target,"Directory",Id="ProgramMenuFolder")
add(target,"Directory",Id="StartupFolder")
feature=add(product,"Feature",Id="App",Title="Jump Master",Level="1")
def directory(node, folder):
    cid=identifier(folder,"C")
    comp=add(node,"Component",Id=cid,Guid=str(uuid5(upgrade,"JumpMaster/"+cid)),Win64="yes")
    add(feature,"ComponentRef",Id=cid)
    add(comp,"RegistryValue",Root="HKCU",Key=r"Software\JumpMaster\Components",Name=cid,Type="integer",Value="1",KeyPath="yes")
    add(comp,"RemoveFolder",Id="R"+cid,On="uninstall")
    if folder==stage:
        add(comp,"Shortcut",Id="JumpMasterStart",Name="Jump Master",Directory="ProgramMenuFolder",
            Target="[INSTALLDIR]JumpMaster.exe",WorkingDirectory="INSTALLDIR",Icon="MainIcon.exe",IconIndex="0")
        add(comp,"RemoveFile",Id="RemoveAutostart",Directory="StartupFolder",Name="Jump Master.lnk",On="uninstall")
    for path in sorted(folder.iterdir()):
        if path.is_dir():
            directory(add(node,"Directory",Id=identifier(path,"D"),Name=path.name),path)
        else:
            add(comp,"File",Id=identifier(path,"F"),Name=path.name,Source=str(path))
directory(install,stage)
ui=add(product,"UI")
add(ui,"UIRef",Id="WixUI_Minimal")
# The last page says what Finish does, and Finish opens the app: nobody has to look for it in the Start menu first.
# Not on an uninstall or a repair, and never in a quiet install, which shows no page.
add(product,"Property",Id="WIXUI_EXITDIALOGOPTIONALTEXT",Value="Finish opens Jump Master. Later you find it in the Start menu.")
add(product,"CustomAction",Id="OpenApp",FileKey=identifier(stage/"JumpMaster.exe","F"),ExeCommand="",Return="asyncNoWait",Impersonate="yes")
add(ui,"Publish",Dialog="ExitDialog",Control="Finish",Event="DoAction",Value="OpenApp").text="NOT Installed"
add(product,"WixVariable",Id="WixUILicenseRtf",Value=str(root/".tools/license.rtf"))
license_text=(root/"LICENSE").read_text(encoding="utf-8").replace("\n","\\par\n")
(root/".tools/license.rtf").write_text(r"{\rtf1\ansi\fs20 "+license_text+"}", encoding="ascii",errors="replace")
ElementTree(wix).write(root/".tools/pc.wxs",encoding="utf-8",xml_declaration=True)
