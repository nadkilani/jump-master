param([string]$BuildName="JumpMaster",[switch]$WorkspacePreview,[switch]$DesktopPreview)
$ErrorActionPreference="Stop"
if($DesktopPreview -and ($WorkspacePreview -or $BuildName -eq "JumpMaster" -or $BuildName -notmatch '^[a-zA-Z0-9_-]+$')){
    throw "Choose a separate build name for the desktop preview."
}
Set-Location (Join-Path $PSScriptRoot "..")
$fx="C:\Windows\Microsoft.NET\Framework64\v4.0.30319"
$wpf="$fx\WPF"
$stage="$PWD\dist\$BuildName"
# The worker: bridge.py and its package beside it (pc/ARCHITECTURE.md).
if($WorkspacePreview){
    New-Item -ItemType Directory -Force "$stage\runtime\freefall_pc" | Out-Null
    Copy-Item pc/freefall_pc/team_text.py "$stage\runtime\freefall_pc" -Force
}else{
    Copy-Item pc/bridge.py "$stage\runtime" -Force
    if (Test-Path -LiteralPath "$stage\runtime\freefall_pc") { Remove-Item -Recurse -Force -LiteralPath "$stage\runtime\freefall_pc" }
    Copy-Item pc/freefall_pc "$stage\runtime\freefall_pc" -Recurse -Force
    Get-ChildItem "$stage\runtime\freefall_pc" -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
}
python pc/bind.py pc/Main.xaml .tools/Bind.cs
if($LASTEXITCODE){throw "Could not generate bindings"}
# File properties and the MSI share the release number in pc/VERSION (refs #54).
$product=if($WorkspacePreview -or $DesktopPreview){"Jump Master Preview"}else{"Jump Master"}
$version=(Get-Content pc/VERSION -Raw).Trim()
if($version -notmatch '^\d+\.\d+\.\d+$'){throw 'Expected major.minor.patch in pc/VERSION'}
Set-Content .tools/Version.cs @"
[assembly: System.Reflection.AssemblyTitle("$product")]
[assembly: System.Reflection.AssemblyProduct("$product")]
[assembly: System.Reflection.AssemblyVersion("$version.0")]
[assembly: System.Reflection.AssemblyFileVersion("$version.0")]
[assembly: System.Reflection.AssemblyInformationalVersion("$version")]
"@
Add-Type -AssemblyName System.Drawing
$img=[Drawing.Bitmap]::new(64,64)
$g=[Drawing.Graphics]::FromImage($img)
$g.SmoothingMode="AntiAlias"
$g.Clear([Drawing.Color]::FromArgb(17,18,16))
$fill=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(236,237,232))
foreach ($coords in @('7 11 57 11 49 23 15 23','18 28 46 28 38 40 26 40','27 45 37 45 32 54')){
    $a=$coords.Split(' ')
    $points=for($i=0;$i -lt $a.Count;$i+=2){ [Drawing.Point]::new([int]$a[$i],[int]$a[$i+1]) }
    $g.FillPolygon($fill,[Drawing.Point[]]$points)
}
$ico=[Drawing.Icon]::FromHandle($img.GetHicon())
$file=[IO.File]::Create("$PWD\.tools\app.ico")
$ico.Save($file);$file.Close();$ico.Dispose();$g.Dispose();$img.Dispose()
if(!$WorkspacePreview){
# The practice window is its own small program (pc/Practice.cs and pc/Practice.xaml), in the app's colours and sizes (pc/Theme.cs).
& "$fx\csc.exe" /nologo /target:winexe /optimize+ /platform:x64 /codepage:65001 /win32icon:.tools\app.ico /resource:pc\Practice.xaml,Practice.xaml "/out:$stage\JumpMasterPractice.exe" /r:System.Xaml.dll "/r:$wpf\PresentationCore.dll" "/r:$wpf\PresentationFramework.dll" "/r:$wpf\WindowsBase.dll" pc\Practice.cs pc\Theme.cs
if($LASTEXITCODE){throw "Practice build failed"}
}
# Every .cs under pc except the compile-check projects and the practice window.
$sources=@(Get-ChildItem pc -Recurse -Filter *.cs | Where-Object { $_.FullName -notlike "*\pc\check\*" -and $_.FullName -notlike "*\pc\Practice.cs" } | ForEach-Object { $_.FullName })
$flags=@("/define:STANDARD")
$output="JumpMaster.exe"
if($DesktopPreview){
    $flags+=@("/define:DESKTOP_PREVIEW")
    $output="JumpMasterDesktopPreview.exe"
}
if($WorkspacePreview){
    $flags+=@("/define:WORKSPACE_PREVIEW","/main:WorkspacePreview")
    $output="JumpMasterPreview.exe"
}
& "$fx\csc.exe" @flags /nologo /target:winexe /optimize+ /platform:x64 /codepage:65001 /win32icon:.tools\app.ico /resource:pc\Main.xaml,Main.xaml "/out:$stage\$output" /r:System.Xaml.dll /r:System.Security.dll /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll "/r:$wpf\PresentationCore.dll" "/r:$wpf\PresentationFramework.dll" "/r:$wpf\WindowsBase.dll" "/r:$wpf\System.Speech.dll" "/r:$wpf\UIAutomationTypes.dll" "/r:$wpf\UIAutomationProvider.dll" "/r:$wpf\UIAutomationClient.dll" @sources .tools\Bind.cs .tools\Version.cs
if($LASTEXITCODE){throw "Desktop build failed"}
