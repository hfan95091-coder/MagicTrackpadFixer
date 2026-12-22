$ErrorActionPreference = 'Continue'

$dir = $PSScriptRoot
if (-not $dir) { $dir = Split-Path -Parent $MyInvocation.MyCommand.Path }
$log = Join-Path $dir 'install.log'
$zip = Join-Path $dir 'Drivers-amd64-ReleaseMSSigned.zip'
$extract = Join-Path $dir 'x'
$inf = Join-Path $extract 'drivers\amd64\AmtPtpDevice.inf'

$lines = @()
$lines += '=== start ' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ==='
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$lines += 'admin = ' + $isAdmin
$lines += 'inf exists = ' + (Test-Path $inf)

# --- restore point (best effort, do not enable System Protection silently) ---
try {
    Checkpoint-Computer -Description 'BeforeAmtPtpInstall' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop
    $lines += 'restore point: created'
} catch {
    $lines += 'restore point: skipped/failed -> ' + $_.Exception.Message
}

# --- extract bundled driver package on demand ---
if (-not (Test-Path $inf) -and (Test-Path $zip)) {
    try {
        Expand-Archive -Path $zip -DestinationPath $extract -Force -ErrorAction Stop
        $lines += 'extracted: ' + $zip
    } catch {
        $lines += 'extract failed: ' + $_.Exception.Message
    }
}

# --- install driver ---
if (Test-Path $inf) {
    $out = & pnputil /add-driver $inf /install 2>&1 | Out-String
    $lines += 'pnputil exit = ' + $LASTEXITCODE
    $lines += $out.Trim()
} else {
    $lines += 'ERROR: inf not found'
}

# --- verify ---
$enum = & pnputil /enum-drivers 2>&1 | Out-String
$hit = ($enum -split "`r?`n" | Select-String -Pattern 'amtptp' -SimpleMatch)
$lines += 'enum hit = ' + (($hit | Measure-Object).Count)
$lines += '=== end ==='

$lines -join "`n" | Out-File -FilePath $log -Encoding utf8
Write-Host ($lines -join "`n")
Start-Sleep -Seconds 4