<#
.SYNOPSIS
Windows PowerShell 5.1 (-STA) acceptance check for Jump Master Compare files.

.DESCRIPTION
Exercises the real WPF Compare files button and the bundled Python worker
(runtime\python.exe -I -B -m freefall.parallel_review from #316) against an
already-staged JumpMaster.exe build using .NET-generated disposable files only.
No mocks, no builds, no links, no screen capture, and no process scans.

Output contains compact timings and PASS/FAIL status only (no user data, paths,
or file contents).
#>
[CmdletBinding()]
param(
    [string]$StageDir = "",
    [ValidateRange(1000, 120000)]
    [int]$TimeoutMs = 30000,
    [ValidateRange(500, 30000)]
    [int]$EditTimeoutMs = 5000,
    [ValidateRange(200, 15000)]
    [int]$DrainTimeoutMs = 2000
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function New-AcceptanceFailure {
    param([Parameter(Mandatory = $true)][string]$Code)
    return (New-Object System.InvalidOperationException ("ACCEPTANCE_FAIL:" + $Code))
}

function Get-FailureCode {
    param([Parameter(Mandatory = $true)][System.Exception]$Exception)
    $curr = $Exception
    while ($null -ne $curr) {
        if (-not [string]::IsNullOrEmpty($curr.Message) -and $curr.Message.StartsWith("ACCEPTANCE_FAIL:", [System.StringComparison]::Ordinal)) {
            return $curr.Message.Substring("ACCEPTANCE_FAIL:".Length)
        }
        $curr = $curr.InnerException
    }
    return ("unexpected_" + $Exception.GetType().Name)
}

function Assert-Condition {
    param(
        [Parameter(Mandatory = $true)][bool]$Condition,
        [Parameter(Mandatory = $true)][string]$Code
    )
    if (-not $Condition) {
        throw (New-AcceptanceFailure -Code $Code)
    }
}

function Get-Sha256Hex {
    param([Parameter(Mandatory = $true)][string]$FilePath)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [System.IO.File]::OpenRead($FilePath)
        try {
            $hashBytes = $sha.ComputeHash($stream)
        } finally {
            $stream.Dispose()
        }
    } finally {
        $sha.Dispose()
    }
    return ([System.BitConverter]::ToString($hashBytes)).Replace("-", "").ToLowerInvariant()
}

function Test-ContainsForbidden {
    param([string]$Text, [string[]]$Forbidden)
    if ([string]::IsNullOrEmpty($Text)) {
        return $false
    }
    foreach ($needle in $Forbidden) {
        if (-not [string]::IsNullOrEmpty($needle) -and $Text.IndexOf($needle, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
            return $true
        }
    }
    return $false
}

function Get-ReflectedFieldValue {
    param(
        [Parameter(Mandatory = $true)][object]$Target,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][System.Reflection.BindingFlags]$Flags
    )
    $field = $Target.GetType().GetField($Name, $Flags)
    if ($null -eq $field) {
        throw (New-AcceptanceFailure -Code ("missing_field_" + $Name))
    }
    return $field.GetValue($Target)
}

function Get-ReflectedPropertyValue {
    param(
        [Parameter(Mandatory = $true)][object]$Target,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][System.Reflection.BindingFlags]$Flags
    )
    $prop = $Target.GetType().GetProperty($Name, $Flags)
    if ($null -eq $prop) {
        throw (New-AcceptanceFailure -Code ("missing_property_" + $Name))
    }
    return $prop.GetValue($Target, $null)
}

function Invoke-ReflectedMethod {
    param(
        [Parameter(Mandatory = $true)][object]$Target,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][System.Reflection.BindingFlags]$Flags,
        [Type[]]$ParamTypes = [Type]::EmptyTypes,
        [object[]]$ArgsList = $null
    )
    $method = $Target.GetType().GetMethod($Name, $Flags, $null, $ParamTypes, $null)
    if ($null -eq $method) {
        throw (New-AcceptanceFailure -Code ("missing_method_" + $Name))
    }
    return $method.Invoke($Target, $ArgsList)
}

function Get-PanelSnapshot {
    param(
        [Parameter(Mandatory = $true)][object]$ReviewPanel,
        [Parameter(Mandatory = $true)][System.Reflection.BindingFlags]$Flags
    )
    return @{
        Workflow          = [string](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "Workflow" -Flags $Flags)
        CanStart          = [bool](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "CanStart" -Flags $Flags)
        IsRunning         = [bool](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "IsRunning" -Flags $Flags)
        HasVerifiedResult = [bool](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "HasVerifiedResult" -Flags $Flags)
        HasProblem        = [bool](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "HasProblem" -Flags $Flags)
        IsObserving       = [bool](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "IsObserving" -Flags $Flags)
        IsPollingActive   = [bool](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "IsPollingActive" -Flags $Flags)
        ReviewText        = [string](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "ReviewText" -Flags $Flags)
        ReviewFactsText   = [string](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "ReviewFactsText" -Flags $Flags)
        StatusSummary     = [string](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "StatusSummary" -Flags $Flags)
        NoticeText        = [string](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "NoticeText" -Flags $Flags)
        LeftShown         = [string](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "LeftShown" -Flags $Flags)
        RightShown        = [string](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "RightShown" -Flags $Flags)
        LeftPathSelected  = [string](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "LeftPathSelected" -Flags $Flags)
        RightPathSelected = [string](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "RightPathSelected" -Flags $Flags)
    }
}

function Get-LogicalText {
    param([object]$RootNode)
    if ($null -eq $RootNode) {
        return ""
    }
    $texts = New-Object System.Collections.Generic.List[string]
    $queue = New-Object System.Collections.Generic.Queue[object]
    $queue.Enqueue($RootNode)
    while ($queue.Count -gt 0) {
        $current = $queue.Dequeue()
        if ($current -is [System.Windows.Controls.TextBlock] -and -not [string]::IsNullOrEmpty($current.Text)) {
            $texts.Add($current.Text)
        }
        if ($current -is [System.Windows.DependencyObject]) {
            foreach ($child in [System.Windows.LogicalTreeHelper]::GetChildren($current)) {
                if ($null -ne $child) {
                    $queue.Enqueue($child)
                }
            }
        }
    }
    return ($texts.ToArray() -join " | ")
}

function Remove-TempFolderSecurely {
    param(
        [Parameter(Mandatory = $true)][string]$TempBase,
        [Parameter(Mandatory = $true)][string]$TempDir,
        [Parameter(Mandatory = $true)][System.Collections.Generic.List[string]]$CreatedFiles
    )
    $prefix = $TempBase.TrimEnd('\') + '\'
    if (-not $TempDir.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $false
    }
    if (-not [System.IO.Directory]::Exists($TempDir)) {
        return $true
    }
    if (([int][System.IO.File]::GetAttributes($TempDir) -band [int][System.IO.FileAttributes]::ReparsePoint) -ne 0) {
        return $false
    }
    $dirPrefix = $TempDir.TrimEnd('\') + '\'
    foreach ($filePath in $CreatedFiles) {
        if (-not $filePath.StartsWith($dirPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $false
        }
        if ([System.IO.File]::Exists($filePath)) {
            if (([int][System.IO.File]::GetAttributes($filePath) -band [int][System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                return $false
            }
            [System.IO.File]::Delete($filePath)
        }
    }
    if ([System.IO.Directory]::GetFileSystemEntries($TempDir).Length -ne 0) {
        return $false
    }
    [System.IO.Directory]::Delete($TempDir, $false)
    return (-not [System.IO.Directory]::Exists($TempDir))
}

function Write-CheckLine {
    param(
        [Parameter(Mandatory = $true)][bool]$Passed,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][long]$ElapsedMs,
        [Parameter(Mandatory = $true)][string]$Detail
    )
    $status = if ($Passed) { "PASS" } else { "FAIL" }
    Write-Output ("{0,-4}  {1,-26} {2,6} ms  {3}" -f $status, $Name, $ElapsedMs, $Detail)
}

function Add-CheckOutcome {
    param(
        [Parameter(Mandatory = $true)][System.Collections.Generic.List[object]]$Sink,
        [Parameter(Mandatory = $true)][bool]$Passed,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][long]$ElapsedMs,
        [Parameter(Mandatory = $true)][string]$Detail
    )
    $Sink.Add([pscustomobject]@{ Name = $Name; Passed = $Passed; Ms = $ElapsedMs; Detail = $Detail })
    Write-CheckLine -Passed $Passed -Name $Name -ElapsedMs $ElapsedMs -Detail $Detail
}

$totalTimer = [System.Diagnostics.Stopwatch]::StartNew()
$results = New-Object System.Collections.Generic.List[object]

$tempBase = ""
$tempDir = ""
$tempDirCreated = $false
$createdFiles = New-Object System.Collections.Generic.List[string]
$desktop = $null
$dispatcher = $null
$prevSyncCtx = $null
$syncCtxInstalled = $false
$cleanupOk = $true
$preflightOk = $false

$nonPubInst = [System.Reflection.BindingFlags]::Instance -bor [System.Reflection.BindingFlags]::NonPublic
$nonPubStat = [System.Reflection.BindingFlags]::Static -bor [System.Reflection.BindingFlags]::NonPublic
$pubInst = [System.Reflection.BindingFlags]::Instance -bor [System.Reflection.BindingFlags]::Public
$pubStat = [System.Reflection.BindingFlags]::Static -bor [System.Reflection.BindingFlags]::Public

try {
    # Preflight: Windows x64, Windows PowerShell 5.1 Desktop CLR, STA apartment.
    Assert-Condition ([System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT) "requires_windows"
    Assert-Condition ([System.Environment]::Is64BitProcess) "requires_64bit_powershell"
    $edition = if ($PSVersionTable.ContainsKey("PSEdition")) { [string]$PSVersionTable["PSEdition"] } else { "Desktop" }
    Assert-Condition ($edition -eq "Desktop" -and $PSVersionTable.PSVersion.Major -eq 5) "requires_windows_powershell_5_1"
    Assert-Condition ([System.Threading.Thread]::CurrentThread.ApartmentState -eq [System.Threading.ApartmentState]::STA) "requires_sta_apartment"

    $stageCandidate = $StageDir
    if ([string]::IsNullOrWhiteSpace($stageCandidate)) {
        $stageCandidate = Join-Path (Split-Path -Parent $PSScriptRoot) "dist\JumpMaster"
    }
    $stageFull = [System.IO.Path]::GetFullPath($stageCandidate)
    $exePath = [System.IO.Path]::Combine($stageFull, "JumpMaster.exe")
    $pythonPath = [System.IO.Path]::Combine([System.IO.Path]::Combine($stageFull, "runtime"), "python.exe")
    Assert-Condition ([System.IO.Directory]::Exists($stageFull)) "missing_stage_dir"
    Assert-Condition ([System.IO.File]::Exists($exePath)) "missing_jumpmaster_exe"
    Assert-Condition ([System.IO.File]::Exists($pythonPath)) "missing_bundled_python"

    Add-Type -AssemblyName PresentationCore
    Add-Type -AssemblyName PresentationFramework
    Add-Type -AssemblyName WindowsBase
    Add-Type -AssemblyName System.Xaml

    $script:DispatcherExitCallback = [System.Windows.Threading.DispatcherOperationCallback]{
        param($frameArg)
        if ($null -ne $frameArg) { $frameArg.Continue = $false }
        return $null
    }

    $script:DispatcherTimerCallback = [System.EventHandler]{
        param($sender, $eventArgs)
        $sender.Stop()
        if ($null -ne $sender.Tag) { $sender.Tag.Continue = $false }
    }

    function Invoke-DispatcherDrain {
        param(
            [Parameter(Mandatory = $true)][System.Windows.Threading.Dispatcher]$TargetDispatcher,
            [int]$SliceMs = 2000
        )
        if ($TargetDispatcher.HasShutdownStarted -or $TargetDispatcher.HasShutdownFinished) {
            throw (New-AcceptanceFailure -Code "dispatcher_shutdown")
        }
        $frame = New-Object System.Windows.Threading.DispatcherFrame
        $timedOut = $false
        $timer = New-Object System.Windows.Threading.DispatcherTimer (
            [System.Windows.Threading.DispatcherPriority]::Send,
            $TargetDispatcher
        )
        $timer.Interval = [System.TimeSpan]::FromMilliseconds([Math]::Max(15, $SliceMs))
        $timer.Tag = $frame
        $timer.add_Tick($script:DispatcherTimerCallback)
        $op = $null
        $timer.Start()
        try {
            $op = $TargetDispatcher.BeginInvoke(
                [System.Windows.Threading.DispatcherPriority]::ApplicationIdle,
                $script:DispatcherExitCallback,
                $frame
            )
            [System.Windows.Threading.Dispatcher]::PushFrame($frame)
            if ($null -ne $op -and $op.Status -ne [System.Windows.Threading.DispatcherOperationStatus]::Completed) {
                $timedOut = $true
                $null = $op.Abort()
            }
        } finally {
            $timer.Stop()
            $timer.remove_Tick($script:DispatcherTimerCallback)
            $timer.Tag = $null
        }
        if ($timedOut) {
            throw (New-AcceptanceFailure -Code "dispatcher_drain_timeout")
        }
    }

    function Wait-TaskWithDispatcher {
        param(
            [Parameter(Mandatory = $true)][System.Windows.Threading.Dispatcher]$TargetDispatcher,
            [Parameter(Mandatory = $true)][System.Threading.Tasks.Task]$Task,
            [int]$WaitMs = 30000,
            [int]$SliceMs = 2000
        )
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        while ($true) {
            $remaining = [int]($WaitMs - $sw.ElapsedMilliseconds)
            if ($remaining -le 0) { throw (New-AcceptanceFailure -Code "comparison_timeout") }
            Invoke-DispatcherDrain -TargetDispatcher $TargetDispatcher -SliceMs ([Math]::Min($SliceMs, [Math]::Max(50, $remaining)))
            if ($Task.IsCompleted) {
                Invoke-DispatcherDrain -TargetDispatcher $TargetDispatcher -SliceMs ([Math]::Min($SliceMs, 500))
                return
            }
            if ($sw.ElapsedMilliseconds -ge $WaitMs) { throw (New-AcceptanceFailure -Code "comparison_timeout") }
            [System.Threading.Thread]::Sleep(5)
        }
    }

    function Wait-InvalidationWithDispatcher {
        param(
            [Parameter(Mandatory = $true)][System.Windows.Threading.Dispatcher]$TargetDispatcher,
            [Parameter(Mandatory = $true)][object]$ReviewPanel,
            [Parameter(Mandatory = $true)][System.Reflection.BindingFlags]$MemberFlags,
            [int]$WaitMs = 5000,
            [int]$SliceMs = 2000
        )
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        while ($true) {
            $remaining = [int]($WaitMs - $sw.ElapsedMilliseconds)
            if ($remaining -le 0) { throw (New-AcceptanceFailure -Code "edit_invalidation_timeout") }
            Invoke-DispatcherDrain -TargetDispatcher $TargetDispatcher -SliceMs ([Math]::Min($SliceMs, [Math]::Max(50, $remaining)))
            $stillVerified = [bool](Get-ReflectedPropertyValue -Target $ReviewPanel -Name "HasVerifiedResult" -Flags $MemberFlags)
            if (-not $stillVerified) {
                Invoke-DispatcherDrain -TargetDispatcher $TargetDispatcher -SliceMs ([Math]::Min($SliceMs, 500))
                return
            }
            if ($sw.ElapsedMilliseconds -ge $WaitMs) { throw (New-AcceptanceFailure -Code "edit_invalidation_timeout") }
            [System.Threading.Thread]::Sleep(5)
        }
    }

    # Create isolated .NET-generated temporary folder and disposable files.
    $tempBase = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
    $tempDir = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($tempBase, "jm-review-accept-" + [System.Guid]::NewGuid().ToString("N")))
    Assert-Condition ($tempDir.StartsWith(($tempBase.TrimEnd('\') + '\'), [System.StringComparison]::OrdinalIgnoreCase)) "unsafe_temp_path"
    Assert-Condition (-not [System.IO.Directory]::Exists($tempDir) -and -not [System.IO.File]::Exists($tempDir)) "temp_collision"

    $null = [System.IO.Directory]::CreateDirectory($tempDir)
    $tempDirCreated = $true
    Assert-Condition (([int][System.IO.File]::GetAttributes($tempDir) -band [int][System.IO.FileAttributes]::ReparsePoint) -eq 0) "temp_dir_reparse_point"

    $utf8NoBom = New-Object System.Text.UTF8Encoding ($false)
    $beforeTxt = [System.IO.Path]::Combine($tempDir, "before.txt")
    $afterTxt = [System.IO.Path]::Combine($tempDir, "after.txt")
    $ledgerCsv = [System.IO.Path]::Combine($tempDir, "ledger.csv")
    $summaryMatchCsv = [System.IO.Path]::Combine($tempDir, "summary-match.csv")
    $summaryMismatchCsv = [System.IO.Path]::Combine($tempDir, "summary-mismatch.csv")
    $stopBeforeTxt = [System.IO.Path]::Combine($tempDir, "stop-before.txt")
    $stopAfterTxt = [System.IO.Path]::Combine($tempDir, "stop-after.txt")
    foreach ($plannedPath in @($beforeTxt, $afterTxt, $ledgerCsv, $summaryMatchCsv, $summaryMismatchCsv, $stopBeforeTxt, $stopAfterTxt)) {
        $createdFiles.Add($plannedPath)
    }

    [System.IO.File]::WriteAllText($beforeTxt, "Schedule`nMonday`n", $utf8NoBom)
    [System.IO.File]::WriteAllText($afterTxt, "Schedule`nFriday`n", $utf8NoBom)
    [System.IO.File]::WriteAllText($ledgerCsv, "account,entry,amount_cents`r`ntravel,air,10400`r`ntravel,refund,-400`r`nfood,lunch,500`r`nTOTAL,,10500`r`n", $utf8NoBom)
    [System.IO.File]::WriteAllText($summaryMatchCsv, "account,amount_cents`r`nfood,500`r`ntravel,10000`r`nTOTAL,10500`r`n", $utf8NoBom)
    [System.IO.File]::WriteAllText($summaryMismatchCsv, "account,amount_cents`r`nfood,600`r`ntravel,9900`r`nTOTAL,10500`r`n", $utf8NoBom)

    $stopLeftBuilder = New-Object System.Text.StringBuilder (65536)
    $stopRightBuilder = New-Object System.Text.StringBuilder (65536)
    for ($i = 1; $i -le 1500; $i++) {
        $null = $stopLeftBuilder.Append("Line ").Append($i).Append(" status alpha`n")
        $suffix = if (($i % 2) -eq 0) { " status beta`n" } else { " status alpha`n" }
        $null = $stopRightBuilder.Append("Line ").Append($i).Append($suffix)
    }
    [System.IO.File]::WriteAllText($stopBeforeTxt, $stopLeftBuilder.ToString(), $utf8NoBom)
    [System.IO.File]::WriteAllText($stopAfterTxt, $stopRightBuilder.ToString(), $utf8NoBom)

    $forbiddenTokens = @($tempDir, $tempBase, $stageFull)

    # Host WPF Application and DispatcherSynchronizationContext for async UI continuations.
    $app = [System.Windows.Application]::Current
    if ($null -eq $app) {
        $app = New-Object System.Windows.Application
        $app.ShutdownMode = [System.Windows.ShutdownMode]::OnExplicitShutdown
    }
    $dispatcher = [System.Windows.Threading.Dispatcher]::CurrentDispatcher
    $prevSyncCtx = [System.Threading.SynchronizationContext]::Current
    [System.Threading.SynchronizationContext]::SetSynchronizationContext(
        (New-Object System.Windows.Threading.DispatcherSynchronizationContext $dispatcher)
    )
    $syncCtxInstalled = $true

    # Load staged JumpMaster.exe, build Desktop(testing=true, workspaceOnly=true), bind static Root.
    $assembly = [System.Reflection.Assembly]::LoadFrom($exePath)
    $desktopType = $assembly.GetType("Desktop", $true)
    $ctor = $desktopType.GetConstructor($nonPubInst, $null, [Type[]]@([bool], [bool]), $null)
    Assert-Condition ($null -ne $ctor) "missing_desktop_ctor"
    $desktop = $ctor.Invoke([object[]]@($true, $true))

    $rootField = $desktopType.GetField("Root", $nonPubStat)
    Assert-Condition ($null -ne $rootField) "missing_desktop_root"
    $rootField.SetValue($null, $stageFull)
    Assert-Condition ([string]$rootField.GetValue($null) -eq $stageFull) "desktop_root_not_bound"
    Assert-Condition ($null -eq (Get-ReflectedFieldValue -Target $desktop -Name "parallelReviewExecutor" -Flags $nonPubInst)) "mock_executor_installed"

    # Register and open Compare files; activate explicitly because test mode sets ShowActivated=false.
    $null = Invoke-ReflectedMethod -Target $desktop -Name "Init_ParallelReview" -Flags $nonPubInst
    $null = Invoke-ReflectedMethod -Target $desktop -Name "OpenParallelReview" -Flags $nonPubInst
    Invoke-DispatcherDrain -TargetDispatcher $dispatcher -SliceMs $DrainTimeoutMs

    $window = Get-ReflectedFieldValue -Target $desktop -Name "parallelReviewWindow" -Flags $nonPubInst
    $panel = Get-ReflectedFieldValue -Target $desktop -Name "parallelReviewPanel" -Flags $nonPubInst
    Assert-Condition ($null -ne $window -and $null -ne $panel) "compare_window_missing"
    Assert-Condition (-not [bool]$window.ShowActivated) "expected_test_mode_show_activated_false"

    $null = Invoke-ReflectedMethod -Target $panel -Name "HandleWindowActivated" -Flags $pubInst
    Invoke-DispatcherDrain -TargetDispatcher $dispatcher -SliceMs $DrainTimeoutMs

    $clickEvent = [System.Windows.Controls.Primitives.ButtonBase]::ClickEvent
    Assert-Condition ($null -ne $clickEvent) "missing_button_click_event"
    $actionButton = [System.Windows.Controls.Button](Get-ReflectedPropertyValue -Target $panel -Name "ActionButton" -Flags $pubInst)
    $problemHost = Get-ReflectedFieldValue -Target $panel -Name "problemHost" -Flags $nonPubInst
    $pairMonitor = Get-ReflectedFieldValue -Target $panel -Name "pairMonitor" -Flags $nonPubInst
    $testPollMs = [int](Get-ReflectedFieldValue -Target $pairMonitor -Name "pollIntervalMs" -Flags $nonPubInst)
    $prodPollField = ($assembly.GetType("ParallelReviewPairMonitor", $true)).GetField("DefaultPollIntervalMs", $pubStat)
    Assert-Condition ($null -ne $prodPollField) "missing_default_poll_const"
    $prodPollMs = [int]$prodPollField.GetValue($null)
    Assert-Condition ($testPollMs -gt 0 -and $prodPollMs -gt $testPollMs) "unexpected_poll_intervals"

    $preflightOk = $true
    Write-Output "# Jump Master Windows comparison acceptance (real WPF Compare button + bundled Python worker, no mocks)"
    Write-Output ("# Scope: button-to-result excludes file selection; test mode polls at {0} ms vs {1} ms in production." -f $testPollMs, $prodPollMs)

    $caseSw = New-Object System.Diagnostics.Stopwatch
    $revisionsPassed = $false
    $beforeTxtHash = ""

    # Check 1: Revisions Monday -> Friday via real WPF Compare button and real Python worker.
    try {
        $null = Invoke-ReflectedMethod -Target $panel -Name "SelectWorkflow" -Flags $pubInst -ParamTypes @([string]) -ArgsList @("revisions")
        $null = Invoke-ReflectedMethod -Target $panel -Name "SetFilesForCheck" -Flags $pubInst -ParamTypes @([string], [string]) -ArgsList @($beforeTxt, $afterTxt)
        Invoke-DispatcherDrain -TargetDispatcher $dispatcher -SliceMs $DrainTimeoutMs

        $pre = Get-PanelSnapshot -ReviewPanel $panel -Flags $pubInst
        Assert-Condition ($pre.LeftPathSelected -eq $beforeTxt -and $pre.RightPathSelected -eq $afterTxt) "revisions_selection_mismatch"
        Assert-Condition ($pre.CanStart -and [bool]$actionButton.IsEnabled) "revisions_cannot_start"
        Assert-Condition (-not (Test-ContainsForbidden -Text $pre.LeftShown -Forbidden $forbiddenTokens) -and -not (Test-ContainsForbidden -Text $pre.RightShown -Forbidden $forbiddenTokens)) "revisions_label_path_leak"
        Assert-Condition ($null -eq (Get-ReflectedFieldValue -Target $desktop -Name "parallelReviewExecutor" -Flags $nonPubInst)) "mock_executor_installed"

        $beforeTxtHash = Get-Sha256Hex -FilePath $beforeTxt
        $afterTxtHashBefore = Get-Sha256Hex -FilePath $afterTxt

        $caseSw.Restart()
        $actionButton.RaiseEvent((New-Object System.Windows.RoutedEventArgs $clickEvent))
        $activeTask = [System.Threading.Tasks.Task](Get-ReflectedPropertyValue -Target $panel -Name "ActiveTask" -Flags $pubInst)
        Wait-TaskWithDispatcher -TargetDispatcher $dispatcher -Task $activeTask -WaitMs $TimeoutMs -SliceMs $DrainTimeoutMs
        $caseSw.Stop()

        Assert-Condition ((Get-Sha256Hex -FilePath $beforeTxt) -eq $beforeTxtHash -and (Get-Sha256Hex -FilePath $afterTxt) -eq $afterTxtHashBefore) "revisions_source_hash_changed"
        $state = Get-PanelSnapshot -ReviewPanel $panel -Flags $pubInst
        Assert-Condition ($state.HasVerifiedResult -and -not $state.HasProblem -and -not $state.IsRunning) "revisions_not_verified"
        Assert-Condition ($state.ReviewFactsText.Contains("Verified in parallel") -and [string]::IsNullOrEmpty($state.StatusSummary)) "revisions_verified_header_invalid"
        Assert-Condition ($state.ReviewText.Contains("Monday") -and $state.ReviewText.Contains("Friday") -and $state.ReviewText.Contains("1 changed section")) "revisions_missing_expected_diff"
        Assert-Condition ($state.IsObserving -and $state.IsPollingActive) "revisions_monitor_not_active"
        Assert-Condition (-not (Test-ContainsForbidden -Text $state.ReviewFactsText -Forbidden $forbiddenTokens) -and -not (Test-ContainsForbidden -Text $state.ReviewText -Forbidden $forbiddenTokens)) "revisions_output_path_leak"

        $revisionsPassed = $true
        Add-CheckOutcome -Sink $results -Passed $true -Name "revisions_text" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail "hashes=unchanged"
    } catch {
        $caseSw.Stop()
        Add-CheckOutcome -Sink $results -Passed $false -Name "revisions_text" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail ("reason=" + (Get-FailureCode -Exception $_.Exception))
    }

    # Check 2: Edit invalidation after verified review (test mode 60 ms poll vs 400 ms prod).
    $caseSw.Reset()
    if (-not $revisionsPassed) {
        Add-CheckOutcome -Sink $results -Passed $false -Name "edit_invalidation" -ElapsedMs 0 -Detail "reason=skipped_after_revisions_failure"
    } else {
        try {
            Start-Sleep -Milliseconds 30
            [System.IO.File]::WriteAllText($afterTxt, "Schedule`nFriday updated`n", $utf8NoBom)

            $caseSw.Restart()
            Wait-InvalidationWithDispatcher -TargetDispatcher $dispatcher -ReviewPanel $panel -MemberFlags $pubInst -WaitMs $EditTimeoutMs -SliceMs $DrainTimeoutMs
            $caseSw.Stop()

            $state = Get-PanelSnapshot -ReviewPanel $panel -Flags $pubInst
            Assert-Condition (-not $state.HasVerifiedResult -and -not $state.HasProblem -and -not $state.IsRunning) "edit_did_not_clear_or_autorun"
            Assert-Condition ([string]::IsNullOrEmpty($state.ReviewText) -and [string]::IsNullOrEmpty($state.ReviewFactsText)) "edit_left_stale_review"
            Assert-Condition (-not $state.IsObserving -and -not $state.IsPollingActive) "edit_kept_observing"
            Assert-Condition ($state.LeftPathSelected -eq $beforeTxt -and $state.RightPathSelected -eq $afterTxt) "edit_lost_selection"
            Assert-Condition ($state.CanStart -and [bool]$actionButton.IsEnabled) "edit_disabled_recompare"
            Assert-Condition ($state.StatusSummary -eq "File changed" -and $state.NoticeText.Contains("Compare files again")) "edit_unexpected_notice"
            Assert-Condition (-not (Test-ContainsForbidden -Text $state.NoticeText -Forbidden $forbiddenTokens)) "edit_notice_path_leak"
            Assert-Condition ((Get-Sha256Hex -FilePath $beforeTxt) -eq $beforeTxtHash) "edit_untouched_hash_changed"

            Add-CheckOutcome -Sink $results -Passed $true -Name "edit_invalidation" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail ("poll={0}ms_test_vs_{1}ms_prod hashes=untouched_unchanged" -f $testPollMs, $prodPollMs)
        } catch {
            $caseSw.Stop()
            Add-CheckOutcome -Sink $results -Passed $false -Name "edit_invalidation" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail ("reason=" + (Get-FailureCode -Exception $_.Exception))
        }
    }

    # Check 3: Exports reconciled per-account CSV totals via real WPF Compare button and real Python worker.
    $caseSw.Reset()
    try {
        $null = Invoke-ReflectedMethod -Target $panel -Name "SelectWorkflow" -Flags $pubInst -ParamTypes @([string]) -ArgsList @("exports")
        $null = Invoke-ReflectedMethod -Target $panel -Name "SetFilesForCheck" -Flags $pubInst -ParamTypes @([string], [string]) -ArgsList @($ledgerCsv, $summaryMatchCsv)
        Invoke-DispatcherDrain -TargetDispatcher $dispatcher -SliceMs $DrainTimeoutMs

        $pre = Get-PanelSnapshot -ReviewPanel $panel -Flags $pubInst
        Assert-Condition ($pre.Workflow -eq "exports" -and $pre.CanStart -and [bool]$actionButton.IsEnabled) "exports_not_ready"
        Assert-Condition ($null -eq (Get-ReflectedFieldValue -Target $desktop -Name "parallelReviewExecutor" -Flags $nonPubInst)) "mock_executor_installed"

        $ledgerHashBefore = Get-Sha256Hex -FilePath $ledgerCsv
        $summaryHashBefore = Get-Sha256Hex -FilePath $summaryMatchCsv

        $caseSw.Restart()
        $actionButton.RaiseEvent((New-Object System.Windows.RoutedEventArgs $clickEvent))
        $activeTask = [System.Threading.Tasks.Task](Get-ReflectedPropertyValue -Target $panel -Name "ActiveTask" -Flags $pubInst)
        Wait-TaskWithDispatcher -TargetDispatcher $dispatcher -Task $activeTask -WaitMs $TimeoutMs -SliceMs $DrainTimeoutMs
        $caseSw.Stop()

        Assert-Condition ((Get-Sha256Hex -FilePath $ledgerCsv) -eq $ledgerHashBefore -and (Get-Sha256Hex -FilePath $summaryMatchCsv) -eq $summaryHashBefore) "exports_source_hash_changed"
        $state = Get-PanelSnapshot -ReviewPanel $panel -Flags $pubInst
        Assert-Condition ($state.HasVerifiedResult -and -not $state.HasProblem -and -not $state.IsRunning) "exports_not_verified"
        Assert-Condition ($state.ReviewFactsText.Contains("Verified in parallel") -and [string]::IsNullOrEmpty($state.StatusSummary)) "exports_verified_header_invalid"
        Assert-Condition ($state.ReviewText.Contains("Totals match") -and $state.ReviewText.Contains("105.00") -and $state.ReviewText.Contains("food    5.00") -and $state.ReviewText.Contains("travel    100.00")) "exports_missing_reconciled_totals"
        Assert-Condition ($state.IsObserving) "exports_monitor_not_active"
        Assert-Condition (-not (Test-ContainsForbidden -Text $state.ReviewFactsText -Forbidden $forbiddenTokens) -and -not (Test-ContainsForbidden -Text $state.ReviewText -Forbidden $forbiddenTokens)) "exports_output_path_leak"

        Add-CheckOutcome -Sink $results -Passed $true -Name "exports_reconciled" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail "hashes=unchanged"
    } catch {
        $caseSw.Stop()
        Add-CheckOutcome -Sink $results -Passed $false -Name "exports_reconciled" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail ("reason=" + (Get-FailureCode -Exception $_.Exception))
    }

    # Check 4: Exports same grand total with wrong per-account totals must be withheld.
    $caseSw.Reset()
    try {
        $null = Invoke-ReflectedMethod -Target $panel -Name "SelectWorkflow" -Flags $pubInst -ParamTypes @([string]) -ArgsList @("exports")
        $null = Invoke-ReflectedMethod -Target $panel -Name "SetFilesForCheck" -Flags $pubInst -ParamTypes @([string], [string]) -ArgsList @($ledgerCsv, $summaryMismatchCsv)
        Invoke-DispatcherDrain -TargetDispatcher $dispatcher -SliceMs $DrainTimeoutMs

        $pre = Get-PanelSnapshot -ReviewPanel $panel -Flags $pubInst
        Assert-Condition (-not $pre.HasVerifiedResult -and -not $pre.IsObserving) "mismatch_prior_state_not_cleared"

        $ledgerHashBefore = Get-Sha256Hex -FilePath $ledgerCsv
        $mismatchHashBefore = Get-Sha256Hex -FilePath $summaryMismatchCsv

        $caseSw.Restart()
        $actionButton.RaiseEvent((New-Object System.Windows.RoutedEventArgs $clickEvent))
        $activeTask = [System.Threading.Tasks.Task](Get-ReflectedPropertyValue -Target $panel -Name "ActiveTask" -Flags $pubInst)
        Wait-TaskWithDispatcher -TargetDispatcher $dispatcher -Task $activeTask -WaitMs $TimeoutMs -SliceMs $DrainTimeoutMs
        $caseSw.Stop()

        Assert-Condition ((Get-Sha256Hex -FilePath $ledgerCsv) -eq $ledgerHashBefore -and (Get-Sha256Hex -FilePath $summaryMismatchCsv) -eq $mismatchHashBefore) "mismatch_source_hash_changed"
        $state = Get-PanelSnapshot -ReviewPanel $panel -Flags $pubInst
        $problemText = Get-LogicalText -RootNode $problemHost

        Assert-Condition (-not $state.HasVerifiedResult -and $state.HasProblem -and -not $state.IsRunning -and -not $state.IsObserving) "mismatch_not_withheld"
        Assert-Condition ([string]::IsNullOrEmpty($state.ReviewText) -and [string]::IsNullOrEmpty($state.ReviewFactsText)) "mismatch_rendered_review"
        Assert-Condition ($problemText.IndexOf("amounts by account do not match", [System.StringComparison]::OrdinalIgnoreCase) -ge 0) "mismatch_missing_conflict_message"
        Assert-Condition ($state.LeftPathSelected -eq $ledgerCsv -and $state.RightPathSelected -eq $summaryMismatchCsv) "mismatch_lost_selection"
        Assert-Condition ($state.CanStart -and [bool]$actionButton.IsEnabled) "mismatch_disabled_recompare"
        Assert-Condition ($state.NoticeText.Contains("Both files stay selected") -and $state.NoticeText.IndexOf("mismatch", [System.StringComparison]::OrdinalIgnoreCase) -ge 0) "mismatch_missing_guidance"
        Assert-Condition (-not (Test-ContainsForbidden -Text $problemText -Forbidden $forbiddenTokens) -and -not (Test-ContainsForbidden -Text $state.NoticeText -Forbidden $forbiddenTokens)) "mismatch_output_path_leak"

        Add-CheckOutcome -Sink $results -Passed $true -Name "exports_mismatch_withheld" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail "hashes=unchanged"
    } catch {
        $caseSw.Stop()
        Add-CheckOutcome -Sink $results -Passed $false -Name "exports_mismatch_withheld" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail ("reason=" + (Get-FailureCode -Exception $_.Exception))
    }

    # Check 5: Stop an in-flight real comparison via the real WPF Stop button.
    $caseSw.Reset()
    try {
        $null = Invoke-ReflectedMethod -Target $panel -Name "SelectWorkflow" -Flags $pubInst -ParamTypes @([string]) -ArgsList @("revisions")
        $null = Invoke-ReflectedMethod -Target $panel -Name "SetFilesForCheck" -Flags $pubInst -ParamTypes @([string], [string]) -ArgsList @($stopBeforeTxt, $stopAfterTxt)
        Invoke-DispatcherDrain -TargetDispatcher $dispatcher -SliceMs $DrainTimeoutMs

        $stopBeforeHashBefore = Get-Sha256Hex -FilePath $stopBeforeTxt
        $stopAfterHashBefore = Get-Sha256Hex -FilePath $stopAfterTxt

        # First click starts the real bundled python.exe worker synchronously before awaiting.
        $actionButton.RaiseEvent((New-Object System.Windows.RoutedEventArgs $clickEvent))
        $activeTask = [System.Threading.Tasks.Task](Get-ReflectedPropertyValue -Target $panel -Name "ActiveTask" -Flags $pubInst)
        Assert-Condition ([bool](Get-ReflectedPropertyValue -Target $panel -Name "IsRunning" -Flags $pubInst)) "stop_compare_not_running"
        Assert-Condition ([string]$actionButton.Content -eq "Stop") "stop_button_label_not_switched"

        # Second click triggers StopComparison(), terminating the job object and worker process.
        $caseSw.Restart()
        $actionButton.RaiseEvent((New-Object System.Windows.RoutedEventArgs $clickEvent))
        Wait-TaskWithDispatcher -TargetDispatcher $dispatcher -Task $activeTask -WaitMs $TimeoutMs -SliceMs $DrainTimeoutMs
        $caseSw.Stop()

        Assert-Condition ((Get-Sha256Hex -FilePath $stopBeforeTxt) -eq $stopBeforeHashBefore -and (Get-Sha256Hex -FilePath $stopAfterTxt) -eq $stopAfterHashBefore) "stop_source_hash_changed"
        $state = Get-PanelSnapshot -ReviewPanel $panel -Flags $pubInst

        Assert-Condition (-not $state.IsRunning -and -not $state.IsObserving -and -not $state.IsPollingActive) "stop_did_not_halt"
        Assert-Condition (-not $state.HasVerifiedResult -and -not $state.HasProblem) "stop_rendered_outcome"
        Assert-Condition ([string]::IsNullOrEmpty($state.ReviewText) -and [string]::IsNullOrEmpty($state.ReviewFactsText)) "stop_left_review"
        Assert-Condition ($state.StatusSummary -eq "Comparison stopped") "stop_unexpected_status"
        Assert-Condition ([string]$actionButton.Content -eq "Compare files" -and [bool]$actionButton.IsEnabled) "stop_button_not_restored"

        Add-CheckOutcome -Sink $results -Passed $true -Name "stop_in_flight" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail "hashes=unchanged"
    } catch {
        $caseSw.Stop()
        Add-CheckOutcome -Sink $results -Passed $false -Name "stop_in_flight" -ElapsedMs $caseSw.ElapsedMilliseconds -Detail ("reason=" + (Get-FailureCode -Exception $_.Exception))
    }
} catch {
    Write-CheckLine -Passed $false -Name "preflight" -ElapsedMs $totalTimer.ElapsedMilliseconds -Detail ("reason=" + (Get-FailureCode -Exception $_.Exception))
} finally {
    if ($null -ne $desktop) {
        try {
            $null = Invoke-ReflectedMethod -Target $desktop -Name "CloseParallelReview" -Flags $nonPubInst
            if ($null -ne $dispatcher -and -not $dispatcher.HasShutdownStarted -and -not $dispatcher.HasShutdownFinished) {
                Invoke-DispatcherDrain -TargetDispatcher $dispatcher -SliceMs 500
            }
        } catch {
            $cleanupOk = $false
        }
        try {
            $tray = Get-ReflectedFieldValue -Target $desktop -Name "tray" -Flags $nonPubInst
            if ($null -ne $tray) { $tray.Dispose() }
        } catch {
            $cleanupOk = $false
        }
    }
    if ($syncCtxInstalled) {
        try { [System.Threading.SynchronizationContext]::SetSynchronizationContext($prevSyncCtx) } catch { $cleanupOk = $false }
    }
    if ($tempDirCreated) {
        try {
            if (-not (Remove-TempFolderSecurely -TempBase $tempBase -TempDir $tempDir -CreatedFiles $createdFiles)) {
                $cleanupOk = $false
            }
        } catch {
            $cleanupOk = $false
        }
    }
}

$totalTimer.Stop()
$passedCount = 0
foreach ($entry in $results) {
    if ($entry.Passed) { $passedCount++ }
}
$expectedCount = 5
$allPassed = $preflightOk -and ($results.Count -eq $expectedCount) -and ($passedCount -eq $expectedCount) -and $cleanupOk
$cleanupTag = if ($cleanupOk) { "ok" } else { "failed" }
$overallTag = if ($allPassed) { "PASS" } else { "FAIL" }
Write-Output ("RESULT {0} ({1}/{2} passed, cleanup={3}, total {4} ms)" -f $overallTag, $passedCount, $expectedCount, $cleanupTag, $totalTimer.ElapsedMilliseconds)

if ($allPassed) { exit 0 }
exit 1
