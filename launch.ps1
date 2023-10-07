#!/usr/bin/env pwsh
# بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
# OCPP Ecosystem Launcher v3.0 — PowerShell (Windows)
# Usage: .\launch.ps1 [-Web] [-All] [-CSMS] [-Station] [-EV] [-Captures] [-Version]

param(
    [switch]$Web,
    [switch]$All,
    [switch]$CSMS,
    [switch]$Station,
    [switch]$EV,
    [switch]$Captures,
    [switch]$Version,
    [switch]$Install,
    [switch]$Help
)

$ErrorActionPreference = "Continue"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VersionFile = Join-Path $ScriptDir "VERSION"
$Ver = if (Test-Path $VersionFile) { Get-Content $VersionFile -Raw | ForEach-Object { $_.Trim() } } else { "3.0.0" }

function Show-Banner {
    Write-Host ""
    Write-Host "  ╔══════════════════════════════════════════════╗" -ForegroundColor Cyan
    Write-Host "  ║     ⚡ OCPP Ecosystem Launcher v$Ver          ║" -ForegroundColor Cyan
    Write-Host "  ║     PowerShell Edition                       ║" -ForegroundColor Cyan
    Write-Host "  ╚══════════════════════════════════════════════╝" -ForegroundColor Cyan
    Write-Host ""
}

function Show-Help {
    Show-Banner
    Write-Host "Usage: .\launch.ps1 [options]"
    Write-Host ""
    Write-Host "  -Web        Start web launcher (recommended)"
    Write-Host "  -All        Start all simulators"
    Write-Host "  -CSMS       Start CSMS only"
    Write-Host "  -Station    Start Station only"
    Write-Host "  -EV         Start EV only"
    Write-Host "  -Captures   Generate protocol captures"
    Write-Host "  -Install    Install Python dependencies"
    Write-Host "  -Version    Show version"
    Write-Host "  -Help       Show this help"
    Write-Host ""
}

function Test-Python {
    try {
        $ver = & python --version 2>&1
        if ($ver -match "Python 3\.(\d+)") {
            $minor = [int]$Matches[1]
            if ($minor -ge 8) {
                Write-Host "  ✓ Python: $ver" -ForegroundColor Green
                return $true
            }
        }
    } catch {}
    Write-Host "  ✗ Python 3.8+ required" -ForegroundColor Red
    return $false
}

function Test-Deps {
    try { python -c "import aiohttp, websockets" 2>$null; return $true } catch { return $false }
}

function Install-Deps {
    Write-Host "  Installing dependencies..." -ForegroundColor Yellow
    $req = Join-Path $ScriptDir "requirements.txt"
    & python -m pip install -r $req --quiet
    if ($LASTEXITCODE -eq 0) { Write-Host "  ✓ Dependencies installed" -ForegroundColor Green }
    else { Write-Host "  ✗ Install failed" -ForegroundColor Red }
}

function Start-Sim {
    param([string]$Name, [string]$Dir, [int]$Port)
    $wd = Join-Path $ScriptDir $Dir
    $script = Join-Path $wd "app.py"
    Write-Host "  Starting $Name..." -ForegroundColor Yellow
    $proc = Start-Process -FilePath python -ArgumentList $script -WorkingDirectory $wd -PassThru -WindowStyle Minimized
    Start-Sleep -Seconds 2
    try {
        $tcp = Test-NetConnection -ComputerName localhost -Port $Port -WarningAction SilentlyContinue
        if ($tcp.TcpTestSucceeded) {
            Write-Host "  ✓ $Name running on :$Port (PID $($proc.Id))" -ForegroundColor Green
        } else {
            Write-Host "  ⚠ $Name started but port $Port not ready yet" -ForegroundColor Yellow
        }
    } catch {
        Write-Host "  ⚠ $Name started (PID $($proc.Id))" -ForegroundColor Yellow
    }
    return $proc
}

# ── Main ──

if ($Version) { Write-Host $Ver; exit 0 }
if ($Help) { Show-Help; exit 0 }

Show-Banner

if (-not (Test-Python)) { exit 1 }

if ($Install) { Install-Deps; exit 0 }

if (-not (Test-Deps)) {
    Write-Host "  ⚠ Missing dependencies. Run: .\launch.ps1 -Install" -ForegroundColor Yellow
    Install-Deps
}

if ($Web) {
    Write-Host "  Starting Web Launcher..." -ForegroundColor Cyan
    & python (Join-Path $ScriptDir "web-launcher.py")
    exit 0
}

if ($Captures) {
    Write-Host "  Generating captures..." -ForegroundColor Cyan
    & python -m protocol_common.generate_captures
    exit 0
}

$procs = @()

if ($All -or $CSMS) { $procs += Start-Sim "CSMS" "csms-sim" 9001 }
if ($All -or $Station) { Start-Sleep -Seconds 1; $procs += Start-Sim "Station" "station-sim" 8080 }
if ($All -or $EV) { Start-Sleep -Seconds 1; $procs += Start-Sim "EV" "ev-sim" 8081 }

if ($procs.Count -eq 0 -and -not ($Web -or $Captures -or $Install)) {
    Show-Help
    exit 0
}

Write-Host ""
Write-Host "  Press Ctrl+C to stop all simulators" -ForegroundColor Gray
try {
    while ($true) { Start-Sleep -Seconds 1 }
} finally {
    Write-Host "`n  Stopping..." -ForegroundColor Yellow
    foreach ($p in $procs) {
        if (-not $p.HasExited) { $p.Kill() }
    }
    Write-Host "  ✓ All stopped" -ForegroundColor Green
}
