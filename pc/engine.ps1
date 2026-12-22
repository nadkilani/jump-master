$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
# The bundled Python (#43). Change these three together. The dates come from PEP 719 and are
# written up in PLAN.md, "Bundled Python", with the steps for a move to a newer Python.
$python='3.13.17'
$pythonHash='9E35319BFFEDAB8B36AD44D8F377CB4F1733BCEC257A0B6D04D94F01486DDB38'
$pythonEnds='2029-10-01' # the month Python 3.13 stops getting security fixes of any kind
if ((Get-Date) -ge [datetime]$pythonEnds) {
    throw "Python $python is out of support since $pythonEnds, so this build would ship a runtime without security fixes. Bundle a newer Python: follow 'Bundled Python' in PLAN.md, then change the version, hash and date at the top of pc/engine.ps1, its python313 file names and scripts/brain-lock-windows.txt."
}
# python.org makes no Windows build of 3.13 after this one, so its later fixes do not reach the app.
Write-Warning "Python $python is the last 3.13 release with a Windows build. Its later security fixes are source only (#43)."
if (Test-Path ".tools\cargo\bin\cargo.exe") {
    $env:RUSTUP_HOME="$PWD\.tools\rustup"
    $env:CARGO_HOME="$PWD\.tools\cargo"
    $env:Path="$env:CARGO_HOME\bin;$env:Path"
}
$env:CARGO_ENCODED_RUSTFLAGS="--remap-path-prefix=$PWD=freefall"+[char]31+"-Ctarget-feature=+crt-static"
cargo build --locked --release --manifest-path clients/Cargo.toml -p freefall-windows --bin freefall-windows
if ($LASTEXITCODE) { throw 'Rust build failed' }
New-Item -Force -ItemType Directory -Path .tools,dist/JumpMaster | Out-Null
$base="$PWD\dist\JumpMaster"
$runtime="$base\runtime"
Copy-Item clients/target/release/freefall-windows.exe $base -Force
Copy-Item LICENSE "$base\LICENSE.txt" -Force
if (!(Test-Path .tools/python.zip)) {
    Invoke-WebRequest https://www.python.org/ftp/python/$python/python-$python-embed-amd64.zip -OutFile .tools/python.zip
}
if ((Get-FileHash .tools/python.zip).Hash -ne $pythonHash) {throw 'Python archive checksum mismatch'}
if (Test-Path $runtime) {
    if ((Resolve-Path -LiteralPath $runtime).Path -ne "$PWD\dist\JumpMaster\runtime") {throw 'Unexpected runtime path'}
    Remove-Item -Recurse -Force -LiteralPath $runtime
}
Expand-Archive .tools/python.zip $runtime
$lib="$runtime\Lib\site-packages"
Set-Content "$runtime\python313._pth" -Encoding ascii -Value @('python313.zip','.','Lib\site-packages','import site')
$flags=@('--disable-pip-version-check','--no-deps','--require-hashes','--only-binary=:all:','--python-version','3.13','-r','scripts/brain-lock-windows.txt')
python -I -m pip download @flags --dest .tools/wheels
if ($LASTEXITCODE) {throw 'Failed to download dependencies'}
python -I -m pip install @flags --no-compile --no-index --find-links .tools/wheels --target $lib
if ($LASTEXITCODE) {throw 'Failed to install dependencies'}
foreach ($name in 'setuptools','_distutils_hack','distutils-precedence.pth','bin','pythonwin','win32com','win32comext','isapi','adodbapi','win32\Demos','win32\test','win32\scripts','win32\libs','win32\include') {
    $path=Join-Path $lib $name
    if (Test-Path -LiteralPath $path) {
        $full=(Resolve-Path -LiteralPath $path).Path
        if (!$full.StartsWith("$lib\")) {throw 'Outside stage'}
        Remove-Item -LiteralPath $full -Force -Recurse
    }
}
Get-ChildItem "$lib\win32" -File | Where-Object { $_.Extension -in '.exe','.pyd','.dll' -and $_.Name -notin 'win32api.pyd','win32job.pyd','_win32sysloader.pyd' } | Remove-Item -Force
Copy-Item src/freefall $lib -Recurse
# The worker: bridge.py and its package beside it (pc/ARCHITECTURE.md).
Copy-Item pc/bridge.py "$runtime" -Force
if (Test-Path -LiteralPath "$runtime\freefall_pc") { Remove-Item -Recurse -Force -LiteralPath "$runtime\freefall_pc" }
Copy-Item pc/freefall_pc "$runtime\freefall_pc" -Recurse -Force
Get-ChildItem "$runtime\freefall_pc" -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
& "$runtime\python.exe" -I -B -c "import sys; sys.path.append(r'$runtime'); import freefall.server, win32job, mcp.os.win32.utilities, bridge; print('Engine imports passed')"
if ($LASTEXITCODE) {throw 'Embedded runtime failed'}
# Offline speech (#22): ONNX Runtime needs the Microsoft C++ runtime (MSVCP140.dll), which
# the embeddable Python does not include; a PC without it gets the reason in Settings.
& "$runtime\python.exe" -I -B -c "import onnxruntime, onnx_asr, numpy, freefall_pc.features.offline_speech; print('Offline speech imports passed')"
if ($LASTEXITCODE) {throw 'Offline speech runtime failed'}
