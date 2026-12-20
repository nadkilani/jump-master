<#
.SYNOPSIS
Self-contained offline build for the Windows perception lab binaries using .NET Framework 4.8 csc.exe.
No NuGet, no external packages, no network access.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$OutDir
)

$ErrorActionPreference = "Stop"

$fw = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319"
$csc = Join-Path $fw "csc.exe"
if (-not (Test-Path -LiteralPath $csc)) {
    throw "Required .NET Framework 4.8 compiler not found at $csc"
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$fixtureOut = Join-Path $OutDir "FixtureHost.exe"
$observerOut = Join-Path $OutDir "ObserverProbe.exe"

Write-Host "Compiling FixtureHost.exe (C# 5 / .NET Framework 4.8)..."
& $csc /nologo /platform:x64 /langversion:5 /target:exe `
    /r:System.Xaml.dll `
    /r:System.Web.Extensions.dll `
    /r:System.Windows.Forms.dll `
    /r:System.Drawing.dll `
    /r:"$fw\WPF\WindowsBase.dll" `
    /r:"$fw\WPF\PresentationCore.dll" `
    /r:"$fw\WPF\PresentationFramework.dll" `
    /out:$fixtureOut `
    (Join-Path $scriptDir "FixtureHost.cs")
if ($LASTEXITCODE -ne 0) { throw "FixtureHost.cs compilation failed (exit $LASTEXITCODE)" }

Write-Host "Compiling ObserverProbe.exe (C# 5 / .NET Framework 4.8)..."
& $csc /nologo /platform:x64 /langversion:5 /target:exe `
    /r:System.Web.Extensions.dll `
    /r:"$fw\WPF\WindowsBase.dll" `
    /r:"$fw\WPF\UIAutomationClient.dll" `
    /r:"$fw\WPF\UIAutomationTypes.dll" `
    /out:$observerOut `
    (Join-Path $scriptDir "ObserverProbe.cs")
if ($LASTEXITCODE -ne 0) { throw "ObserverProbe.cs compilation failed (exit $LASTEXITCODE)" }

Write-Host "Built: $fixtureOut"
Write-Host "Built: $observerOut"
