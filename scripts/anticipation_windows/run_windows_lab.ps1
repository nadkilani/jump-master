<#
.SYNOPSIS
Run the cross-process Windows perception lab (WPF + WinForms), score independent ground truth
vs measured observations, and emit #295-compatible observed replay v1 traces.

.EXAMPLE
# Quick smoke test (~15 seconds)
pwsh -NoProfile -File scripts/anticipation_windows/run_windows_lab.ps1 -Smoke

.EXAMPLE
# Full reproducible >=100-trial dataset run (120 trials, train + holdout, + 8 #295 workflow traces per toolkit)
pwsh -NoProfile -File scripts/anticipation_windows/run_windows_lab.ps1 -Seed 20261220 -Trials 120
#>
param(
    [int]$Seed = 20261220,
    [int]$Trials = 120,
    [switch]$Smoke,
    [switch]$SkipWorkflowTraces,
    [string]$Python = "python",
    [string]$OutDir = ""
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = (Resolve-Path (Join-Path $scriptDir "..\..")).Path
$labPy = Join-Path $scriptDir "perception_lab.py"
$buildPs1 = Join-Path $scriptDir "build_windows.ps1"

if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $tag = if ($Smoke) { "smoke" } else { "full_$Seed" }
    $OutDir = Join-Path $repoRoot (".scratch\anticipation_windows_" + $tag)
}

$binDir = Join-Path $OutDir "bin"
$artifactDir = Join-Path $OutDir "synthetic_artifacts"
$wfRawDir = Join-Path $OutDir "workflow_raw"
New-Item -ItemType Directory -Force -Path $OutDir, $binDir, $artifactDir, $wfRawDir | Out-Null

# 1. Self-contained offline build (.NET Framework 4.8 csc.exe).
& $buildPs1 -OutDir $binDir
$fixtureExe = Join-Path $binDir "FixtureHost.exe"
$observerExe = Join-Path $binDir "ObserverProbe.exe"

# 2. Generate reproducible seeded schedules.
$genArgs = @($labPy, "generate", "--seed", "$Seed", "--trials", "$Trials", "--out", $OutDir)
if ($Smoke) { $genArgs += "--smoke"; $genArgs += "--fast-late" }
& $Python @genArgs
if ($LASTEXITCODE -ne 0) { throw "Schedule generation failed" }

function Format-WinArg {
    param([string]$Value)
    if ($Value -match '[\s"]') {
        return '"' + ($Value -replace '"', '\"') + '"'
    }
    return $Value
}

function Invoke-CrossProcessPair {
    param(
        [string]$Toolkit,
        [string]$Mode,
        [string]$SchedulePath,
        [string]$GroundTruthPath,
        [string]$ObsOutPath,
        [string]$Scenario = "",
        [int]$TimeoutSeconds = 180
    )

    $nonce = [guid]::NewGuid().ToString("N").Substring(0, 10)
    $readyFile = Join-Path $OutDir ("ready_" + $Toolkit + "_" + $nonce + ".json")
    $startEventName = "Local\JumpMasterLabStart-" + $nonce
    $qpcOrigin = [System.Diagnostics.Stopwatch]::GetTimestamp()

    $fixArgs = @(
        "--toolkit", $Toolkit,
        "--mode", $Mode,
        "--schedule", $SchedulePath,
        "--artifact-dir", $artifactDir,
        "--ready-file", $readyFile,
        "--start-event", $startEventName,
        "--qpc-origin", "$qpcOrigin",
        "--nonce", $nonce
    )
    if (-not [string]::IsNullOrEmpty($GroundTruthPath)) {
        $fixArgs += @("--ground-truth", $GroundTruthPath)
    }
    if (-not [string]::IsNullOrEmpty($Scenario)) {
        $fixArgs += @("--scenario", $Scenario)
    }
    $fixArgLine = ($fixArgs | ForEach-Object { Format-WinArg $_ }) -join " "

    $startEv = New-Object System.Threading.EventWaitHandle($false, [System.Threading.EventResetMode]::ManualReset, $startEventName)
    $fixtureProc = $null
    $observerProc = $null
    try {
        $fixtureProc = Start-Process -FilePath $fixtureExe -ArgumentList $fixArgLine -NoNewWindow -PassThru
        # Windows PowerShell 5.1 needs a cached handle to read ExitCode after WaitForExit.
        $null = $fixtureProc.Handle

        # Wait for FixtureHost to show its disposable window and write PID/HWND handshake only.
        $waitDeadline = [DateTime]::UtcNow.AddSeconds(15)
        while (-not (Test-Path -LiteralPath $readyFile)) {
            if ($fixtureProc.HasExited) {
                throw "FixtureHost ($Toolkit/$Mode/$Scenario) exited early with code $($fixtureProc.ExitCode)"
            }
            if ([DateTime]::UtcNow -gt $waitDeadline) {
                throw "Timed out waiting for FixtureHost handshake ($Toolkit/$Mode/$Scenario)"
            }
            Start-Sleep -Milliseconds 20
        }

        $handshake = Get-Content -LiteralPath $readyFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if ([int]$handshake.pid -ne $fixtureProc.Id) {
            throw "Handshake PID mismatch: expected $($fixtureProc.Id), got $($handshake.pid)"
        }

        # Launch ObserverProbe in a SEPARATE process with ONLY verified identity & clock origin.
        $obsArgs = @(
            "--pid", "$($handshake.pid)",
            "--hwnd", "$($handshake.hwnd)",
            "--title-prefix", "JumpMasterPerceptionFixture-$Toolkit-$nonce",
            "--toolkit", $Toolkit,
            "--artifact-dir", $artifactDir,
            "--out", $ObsOutPath,
            "--start-event", $startEventName,
            "--qpc-origin", "$qpcOrigin",
            "--max-seconds", "$TimeoutSeconds"
        )
        if ($Mode -eq "workflow") { $obsArgs += "--workflow-clock" }
        $obsArgLine = ($obsArgs | ForEach-Object { Format-WinArg $_ }) -join " "
        $observerProc = Start-Process -FilePath $observerExe -ArgumentList $obsArgLine -NoNewWindow -PassThru
        $null = $observerProc.Handle

        if (-not $fixtureProc.WaitForExit($TimeoutSeconds * 1000)) {
            throw "FixtureHost timed out after $TimeoutSeconds seconds"
        }
        if (-not $observerProc.WaitForExit(15000)) {
            throw "ObserverProbe did not exit after fixture closed"
        }
        if ($fixtureProc.ExitCode -ne 0) {
            throw "FixtureHost failed with exit code $($fixtureProc.ExitCode)"
        }
        if ($observerProc.ExitCode -ne 0) {
            throw "ObserverProbe failed with exit code $($observerProc.ExitCode)"
        }
    }
    finally {
        if ($observerProc -ne $null -and -not $observerProc.HasExited) {
            try { $observerProc.Kill() } catch {}
        }
        if ($fixtureProc -ne $null -and -not $fixtureProc.HasExited) {
            try { $fixtureProc.Kill() } catch {}
        }
        $startEv.Dispose()
        if (Test-Path -LiteralPath $readyFile) {
            Remove-Item -LiteralPath $readyFile -Force -ErrorAction SilentlyContinue
        }
    }
}

# 3. Run cross-process trial suites on WPF and WinForms.
foreach ($tk in @("wpf", "winforms")) {
    Write-Host "Running cross-process $tk trial suite..."
    Invoke-CrossProcessPair `
        -Toolkit $tk `
        -Mode "trials" `
        -SchedulePath (Join-Path $OutDir "schedule_$tk.json") `
        -GroundTruthPath (Join-Path $OutDir "ground_truth_$tk.jsonl") `
        -ObsOutPath (Join-Path $OutDir "observations_$tk.jsonl") `
        -TimeoutSeconds 240
}

# 4. Run the 8 #295 shared-workflow scenarios per toolkit (each isolated cross-process).
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
if (-not $SkipWorkflowTraces) {
    foreach ($tk in @("wpf", "winforms")) {
        $wfSchedPath = Join-Path $OutDir "workflow_schedule_$tk.json"
        $wfDoc = Get-Content -LiteralPath $wfSchedPath -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($scObj in $wfDoc.scenarios) {
            $sc = [string]$scObj.scenario
            Write-Host "Running cross-process $tk workflow scenario: $sc..."
            $meta = @{ scenario = $sc; scope = [string]$scObj.scope; deadline_ms = [int]$scObj.deadline_ms } | ConvertTo-Json -Compress
            [System.IO.File]::WriteAllText((Join-Path $wfRawDir "workflow_meta_${tk}_${sc}.json"), $meta, $utf8NoBom)
            Invoke-CrossProcessPair `
                -Toolkit $tk `
                -Mode "workflow" `
                -Scenario $sc `
                -SchedulePath $wfSchedPath `
                -GroundTruthPath "" `
                -ObsOutPath (Join-Path $wfRawDir "workflow_obs_${tk}_${sc}.jsonl") `
                -TimeoutSeconds 30
        }
    }
}

# 5. Score ground truth vs observations and export + strictly validate #295 replay v1 traces.
& $Python $labPy score --run-dir $OutDir --seed "$Seed" --source windows_cross_process
if ($LASTEXITCODE -ne 0) { throw "Scoring failed" }

Write-Host ""
Write-Host "Outputs written to: $OutDir"
Write-Host "  Dataset:         $(Join-Path $OutDir 'dataset.jsonl')"
Write-Host "  Summary:         $(Join-Path $OutDir 'summary.json')"
if (-not $SkipWorkflowTraces) {
    Write-Host "  WPF #295 traces: $(Join-Path $OutDir 'traces_wpf')"
    Write-Host "  WF  #295 traces: $(Join-Path $OutDir 'traces_winforms')"
}

# Check smoke decisions after all observations have been recorded.
if ($Smoke -and -not $SkipWorkflowTraces) {
    $summary = Get-Content -LiteralPath (Join-Path $OutDir 'summary.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($tk in 'wpf', 'winforms') {
        $plan = Get-Content -LiteralPath (Join-Path $OutDir "workflow_schedule_$tk.json") -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($case in $plan.scenarios) {
            $hits = @($summary.workflow_outcomes | Where-Object { $_.toolkit -eq $tk -and $_.scenario -eq $case.scenario })
            if ($hits.Count -ne 1 -or $hits[0].decision -ne $case.expected_decision -or
                $hits[0].deadline_ms -ne $case.deadline_ms -or $hits[0].evidence_ok -ne $true) {
                throw "Smoke failed for $tk/$($case.scenario). Expected $($case.expected_decision), got $($hits.Count) result(s) [$($hits.decision -join ', ')]. Evidence matched [$($hits.evidence_ok -join ', ')]."
            }
        }
    }
}
