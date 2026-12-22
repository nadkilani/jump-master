# Builds a signed Jump Master release (issue 35). Read pc/RELEASING.md first.
#
#   ./pc/release.ps1 -Version 0.4.1 -UpdateKey D:\keys\freefall-update.pem -Thumbprint <40 hex>
#
# Signs JumpMaster.exe, freefall-windows.exe and JumpMasterPractice.exe before they are
# packaged, signs the MSI, verifies every signature with signtool and
# Get-AuthenticodeSignature, checks that the copies inside the MSI and the portable zip are the signed ones, then signs
# the update manifest with the Ed25519 key and writes dist\release. It stops, with no
# release, if any shipped .exe of ours is unsigned or a signature does not verify.
#
# The certificate is the one in the CurrentUser or LocalMachine store with this
# thumbprint (-Thumbprint, or FREEFALL_SIGN_THUMBPRINT set by the release environment).
# The update key is a file outside this repository; it is read, never copied.
# The ordinary CI build (pc/package.ps1) stays unsigned; only this script signs.
param(
    [Parameter(Mandatory=$true)][string]$Version,
    [Parameter(Mandatory=$true)][string]$UpdateKey,
    [string]$Thumbprint=$env:FREEFALL_SIGN_THUMBPRINT,
    [string]$TimestampUrl='http://timestamp.digicert.com',
    [string]$Publisher=''
)
$ErrorActionPreference='Stop'
Set-Location (Join-Path $PSScriptRoot "..")
if($Version -notmatch '^\d+\.\d+\.\d+$'){throw "Version must look like 1.2.3"}
if(!$Thumbprint -or $Thumbprint -notmatch '^[0-9A-Fa-f]{40}$'){throw 'Give the code-signing certificate thumbprint with -Thumbprint or FREEFALL_SIGN_THUMBPRINT'}
$Thumbprint=$Thumbprint.ToUpperInvariant()
$cert=Get-ChildItem Cert:\CurrentUser\My,Cert:\LocalMachine\My | Where-Object { $_.Thumbprint -eq $Thumbprint } | Select-Object -First 1
if(!$cert){throw "No certificate with thumbprint $Thumbprint in the CurrentUser or LocalMachine store"}
if(!$cert.HasPrivateKey){throw "The certificate $Thumbprint has no private key on this machine"}
$keyPath=(Resolve-Path -LiteralPath $UpdateKey).Path
if($keyPath.StartsWith("$PWD\",[StringComparison]::OrdinalIgnoreCase)){throw 'Keep the update key outside this repository'}
$signtool=Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
    Sort-Object { [version]($_.Directory.Parent.Name) } -Descending | Select-Object -First 1
if(!$signtool){throw 'signtool.exe not found: install the Windows SDK signing tools'}

function Sign([string]$file){
    & $signtool.FullName sign /sha1 $Thumbprint /fd SHA256 /tr $TimestampUrl /td SHA256 /d 'Jump Master' $file
    if($LASTEXITCODE){throw "Signing failed: $file"}
}
function Verify([string]$file){
    & $signtool.FullName verify /pa $file
    if($LASTEXITCODE){throw "Signature does not verify: $file"}
    $s=Get-AuthenticodeSignature -LiteralPath $file
    if($s.Status -ne 'Valid'){throw "Signature is $($s.Status): $file"}
    if($s.SignerCertificate.Thumbprint -ne $Thumbprint){throw "Signed by another certificate: $file"}
    if(!$s.TimeStamperCertificate){throw "Signature has no timestamp: $file"}
}
# Every .exe we ship under $root. The runtime folder is Python's, signed by python.org.
function Get-OwnExe([string]$root){
    Get-ChildItem -LiteralPath $root -Recurse -File -Filter *.exe |
        Where-Object { $_.FullName.Substring($root.Length) -notmatch '[\\/]runtime[\\/]' }
}

if(Test-Path -LiteralPath dist\release){Remove-Item -LiteralPath dist\release -Recurse -Force}
./pc/engine.ps1
./pc/ui.ps1
$stage="$PWD\dist\JumpMaster"
$binaries=@('JumpMaster.exe','freefall-windows.exe','JumpMasterPractice.exe')
foreach($n in $binaries){ Sign "$stage\$n"; Verify "$stage\$n" }
./pc/package.ps1
$msi="$PWD\dist\JumpMaster-Setup-x64.msi"
Sign $msi
Verify $msi

# The copies that ship inside the MSI and the zip are the signed ones.
$check="$PWD\.tools\release-check"
if(Test-Path -LiteralPath $check){Remove-Item -LiteralPath $check -Recurse -Force}
New-Item -ItemType Directory -Path $check | Out-Null
$p=Start-Process msiexec.exe -ArgumentList "/a ""$msi"" /qn TARGETDIR=""$check\msi"" /L*v ""$check\extract.log""" -WindowStyle Hidden -PassThru -Wait
if($p.ExitCode){throw "MSI extraction failed ($($p.ExitCode))"}
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::ExtractToDirectory("$PWD\dist\JumpMaster-Portable-x64.zip","$check\zip")
foreach($where in 'msi','zip'){
    # Every .exe of ours, not only the list: one that nobody added to $binaries fails here.
    foreach($f in Get-OwnExe "$check\$where"){ Verify $f.FullName }
    foreach($n in $binaries){
        $found=@(Get-ChildItem "$check\$where" -Recurse -Filter $n)
        if($found.Count -ne 1){throw "$n is missing from the $where"}
        Verify $found[0].FullName
        if((Get-FileHash $found[0].FullName).Hash -ne (Get-FileHash "$stage\$n").Hash){throw "$n in the $where is not the signed build"}
    }
}

if(!$Publisher){$Publisher=$cert.GetNameInfo([Security.Cryptography.X509Certificates.X509NameType]::SimpleName,$false)}
# The packaged runtime has the brain and cryptography; nothing else is installed for this.
& "$stage\runtime\python.exe" -I -B scripts/ci/pc_release.py finish --dist dist --version $Version --key-file $keyPath --out dist\release --publisher $Publisher
if($LASTEXITCODE){throw 'Release refused'}
Verify "$PWD\dist\release\JumpMaster-Setup-x64.msi"
& "$stage\runtime\python.exe" -I -B scripts/ci/pc_release.py check dist\release
if($LASTEXITCODE){throw 'Release refused'}
Get-Content dist\release\SHA256SUMS.txt
Write-Host "Release ready in dist\release. Upload every file in it to the v$Version release on GitHub."
