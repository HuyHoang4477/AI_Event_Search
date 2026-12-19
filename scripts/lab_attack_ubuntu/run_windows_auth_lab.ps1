<#
.SYNOPSIS
    Safe Windows Sandbox / Windows VM companion script for AI Event Search
    `winsec_logon` (Event ID 4624 / 4625) SIEM telemetry validation.

.DESCRIPTION
    Creates 5 non-admin local lab accounts (`lab_win_*`), enables Windows Logon
    auditing, and exercises T1110 & T1078 authentication telemetry patterns against
    local loopback (`\\127.0.0.1\IPC$`) or an isolated RFC 1918 lab host.

    SAFETY: Run ONLY inside Windows Sandbox or an isolated Windows VM.
    Never run against primary workstation Administrator or Microsoft accounts.

.EXAMPLE
    .\run_windows_auth_lab.ps1 -DryRun
.EXAMPLE
    .\run_windows_auth_lab.ps1 -Phases all
.EXAMPLE
    .\run_windows_auth_lab.ps1 -Scenario t1110_password_spray
.EXAMPLE
    .\run_windows_auth_lab.ps1 -Cleanup
#>
[CmdletBinding()]
param(
    [string]$TargetHost = "127.0.0.1",
    [string]$LabPassword = "LabWinAuth@2026!",
    [ValidateSet("all", "t1110", "t1078")]
    [string]$Phases = "all",
    [ValidateSet(
        "t1110_single_ip",
        "t1110_single_account",
        "t1110_password_spray",
        "t1110_rate_spike",
        "t1110_fail_then_success",
        "t1078_baseline_valid",
        "t1078_off_hours_check",
        "t1078_activity_burst",
        "t1078_fail_then_ok"
    )]
    [string]$Scenario,
    [int]$DelayMs = 400,
    [switch]$DryRun,
    [switch]$Cleanup
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Continue"

$LabAccounts = @(
    "lab_win_victim",
    "lab_win_target",
    "lab_win_alice",
    "lab_win_bob",
    "lab_win_burst"
)

$UnknownAccounts = @(
    "lab_win_unknown_01",
    "lab_win_unknown_02",
    "lab_win_unknown_03",
    "lab_win_unknown_04",
    "lab_win_unknown_05",
    "lab_win_unknown_06",
    "lab_win_unknown_07"
)

function Test-AllowedLabTarget {
    param([string]$Addr)
    if ($Addr -eq "127.0.0.1") { return $true }
    $parsed = $null
    if (-not [System.Net.IPAddress]::TryParse($Addr, [ref]$parsed)) {
        return $false
    }
    if ($parsed.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
        return $false
    }
    $bytes = $parsed.GetAddressBytes()
    if ($bytes[0] -eq 10) { return $true }
    if ($bytes[0] -eq 172 -and $bytes[1] -ge 16 -and $bytes[1] -le 31) { return $true }
    if ($bytes[0] -eq 192 -and $bytes[1] -eq 168) { return $true }
    return $false
}

function Write-Info([string]$Msg) { Write-Host "[INFO] $Msg" -ForegroundColor Cyan }
function Write-Ok([string]$Msg)   { Write-Host "[OK]   $Msg" -ForegroundColor Green }
function Write-Warn([string]$Msg) { Write-Host "[WARN] $Msg" -ForegroundColor Yellow }

if (-not (Test-AllowedLabTarget -Addr $TargetHost)) {
    Write-Error "TargetHost '$TargetHost' is not 127.0.0.1 or an RFC 1918 private IPv4 address. Aborting."
    exit 2
}

$ipcShare = "\\$TargetHost\IPC$"

function Invoke-LabCleanup {
    Write-Info "Cleaning up Windows lab accounts and IPC$ sessions..."
    if ($DryRun) {
        Write-Info "[DRY-RUN] Would disconnect $ipcShare and delete accounts: $($LabAccounts -join ', ')"
        return
    }
    & net use $ipcShare /delete /y 2>$null | Out-Null
    foreach ($acct in $LabAccounts) {
        & net user $acct /delete 2>$null | Out-Null
    }
    Write-Ok "Cleanup finished for accounts: $($LabAccounts -join ', ')"
}

if ($Cleanup) {
    Invoke-LabCleanup
    exit 0
}

function Initialize-LabAccounts {
    Write-Info "Ensuring 5 non-admin local lab accounts and Logon auditing are enabled..."
    if ($DryRun) {
        Write-Info "[DRY-RUN] Would enable Logon success/failure auditing and create: $($LabAccounts -join ', ')"
        return
    }
    & auditpol /set /subcategory:"Logon" /success:enable /failure:enable | Out-Null
    foreach ($acct in $LabAccounts) {
        $exists = (& net user $acct 2>$null)
        if ($LASTEXITCODE -ne 0) {
            & net user $acct $LabPassword /add /y 2>$null | Out-Null
        } else {
            & net user $acct $LabPassword 2>$null | Out-Null
        }
        # Guarantee the lab account is never in Administrators.
        & net localgroup Administrators $acct /delete 2>$null | Out-Null
    }
    Write-Ok "Prepared non-admin lab accounts: $($LabAccounts -join ', ')"
}

function Invoke-LogonCheck {
    param(
        [string]$User,
        [string]$Secret,
        [switch]$ExpectSuccess
    )
    if ($DryRun) {
        return
    }
    & net use $ipcShare /delete /y 2>$null | Out-Null
    & net use $ipcShare $Secret /user:$User 2>$null | Out-Null
    if ($ExpectSuccess) {
        & net use $ipcShare /delete /y 2>$null | Out-Null
    }
    if ($DelayMs -gt 0) {
        Start-Sleep -Milliseconds $DelayMs
    }
}

Initialize-LabAccounts

$summary = [System.Collections.Generic.List[object]]::new()

if ($Scenario) {
    $selectedScenarios = @($Scenario)
} elseif ($Phases -eq "all") {
    $selectedScenarios = @(
        "t1110_single_ip",
        "t1110_single_account",
        "t1110_password_spray",
        "t1110_rate_spike",
        "t1110_fail_then_success",
        "t1078_baseline_valid",
        "t1078_off_hours_check",
        "t1078_activity_burst",
        "t1078_fail_then_ok"
    )
} elseif ($Phases -eq "t1110") {
    $selectedScenarios = @(
        "t1110_single_ip",
        "t1110_single_account",
        "t1110_password_spray",
        "t1110_rate_spike",
        "t1110_fail_then_success"
    )
} else {
    $selectedScenarios = @(
        "t1078_baseline_valid",
        "t1078_off_hours_check",
        "t1078_activity_burst",
        "t1078_fail_then_ok"
    )
}

if ($Scenario) {
    Write-Info "Running only scenario '$Scenario' (-Scenario overrides -Phases)."
}

if ($selectedScenarios -contains "t1110_single_ip") {
    Write-Info "Running T1110 #1 (single_ip): 25 failed Event 4625 checks on lab_win_victim..."
    1..25 | ForEach-Object { Invoke-LogonCheck -User "lab_win_victim" -Secret "InvalidLabToken_S1_$_" }
    $summary.Add([pscustomobject]@{ Scenario = "t1110_single_ip"; Technique = "T1110"; Failed = 25; Succeeded = 0 })
}

if ($selectedScenarios -contains "t1110_single_account") {
    Write-Info "Running T1110 #2 (single_account): 24 failed Event 4625 checks targeting lab_win_target..."
    1..24 | ForEach-Object { Invoke-LogonCheck -User "lab_win_target" -Secret "InvalidLabToken_S2_$_" }
    $summary.Add([pscustomobject]@{ Scenario = "t1110_single_account"; Technique = "T1110"; Failed = 24; Succeeded = 0 })
}

if ($selectedScenarios -contains "t1110_password_spray") {
    Write-Info "Running T1110 #3 (password_spray): 12 accounts (5 lab + 7 unknown) x 2 rounds..."
    $sprayList = $LabAccounts + $UnknownAccounts
    1..2 | ForEach-Object {
        $round = $_
        foreach ($acct in $sprayList) {
            Invoke-LogonCheck -User $acct -Secret "InvalidLabSpray_$round"
        }
    }
    $summary.Add([pscustomobject]@{ Scenario = "t1110_password_spray"; Technique = "T1110"; Failed = ($sprayList.Count * 2); Succeeded = 0 })
}

if ($selectedScenarios -contains "t1110_rate_spike") {
    Write-Info "Running T1110 #4 (rate_spike): 30 rapid failed Event 4625 checks..."
    $savedDelay = $DelayMs
    $DelayMs = 100
    1..30 | ForEach-Object { Invoke-LogonCheck -User "lab_win_victim" -Secret "InvalidLabSpike_$_" }
    $DelayMs = $savedDelay
    $summary.Add([pscustomobject]@{ Scenario = "t1110_rate_spike"; Technique = "T1110"; Failed = 30; Succeeded = 0 })
}

if ($selectedScenarios -contains "t1110_fail_then_success") {
    Write-Info "Running T1110 #5 (fail_then_success): 15 Event 4625 + 1 Event 4624 on lab_win_victim..."
    1..15 | ForEach-Object { Invoke-LogonCheck -User "lab_win_victim" -Secret "InvalidLabFts_$_" }
    Invoke-LogonCheck -User "lab_win_victim" -Secret $LabPassword -ExpectSuccess
    $summary.Add([pscustomobject]@{ Scenario = "t1110_fail_then_success"; Technique = "T1110"; Failed = 15; Succeeded = 1 })
}

if ($selectedScenarios -contains "t1078_baseline_valid") {
    Write-Info "Running T1078 baseline valid-login scenario..."
    1..2 | ForEach-Object { Invoke-LogonCheck -User "lab_win_alice" -Secret $LabPassword -ExpectSuccess }
    $summary.Add([pscustomobject]@{ Scenario = "t1078_baseline_valid"; Technique = "T1078"; Failed = 0; Succeeded = 2 })
}

if ($selectedScenarios -contains "t1078_off_hours_check") {
    Write-Info "Running T1078 off-hours login scenario..."
    1..3 | ForEach-Object { Invoke-LogonCheck -User "lab_win_bob" -Secret $LabPassword -ExpectSuccess }
    $summary.Add([pscustomobject]@{ Scenario = "t1078_off_hours_check"; Technique = "T1078"; Failed = 0; Succeeded = 3 })
}

if ($selectedScenarios -contains "t1078_activity_burst") {
    Write-Info "Running T1078 activity-burst scenario..."
    1..6 | ForEach-Object { Invoke-LogonCheck -User "lab_win_burst" -Secret $LabPassword -ExpectSuccess }
    $summary.Add([pscustomobject]@{ Scenario = "t1078_activity_burst"; Technique = "T1078"; Failed = 0; Succeeded = 6 })
}

if ($selectedScenarios -contains "t1078_fail_then_ok") {
    Write-Info "Running T1078 fail-then-success scenario..."
    1..12 | ForEach-Object { Invoke-LogonCheck -User "lab_win_victim" -Secret "InvalidLabT1078_$_" }
    1..4  | ForEach-Object { Invoke-LogonCheck -User "lab_win_victim" -Secret $LabPassword -ExpectSuccess }
    $summary.Add([pscustomobject]@{ Scenario = "t1078_fail_then_ok"; Technique = "T1078"; Failed = 12; Succeeded = 4 })
}

Write-Host ""
Write-Ok ("Windows Auth Lab Telemetry Complete ({0})" -f ($(if ($DryRun) { "DRY-RUN" } else { "LIVE" })))
$summary | Format-Table -AutoSize
Write-Info "Wait 20-30s for AES Windows Collector (winsec_logon) to forward Event ID 4624/4625."
Write-Info "When finished testing, remove lab accounts with: .\run_windows_auth_lab.ps1 -Cleanup"
