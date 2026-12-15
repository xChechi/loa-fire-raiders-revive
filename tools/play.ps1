<#
.SYNOPSIS
    One click to play: start the LOA server, the LOA_API30 emulator and the game.

.DESCRIPTION
    - Starts `py -3.14 -m server` in the background from the repo root. Its console
      output goes to data/logs/console-<date>-<HHmmss>.out.log / .err.log (one pair per
      start, so a second start on the same day keeps the first one's); the server's own log
      is data/logs/server-<date>.log and it backs up data/player.db into data/backups
      at every start (settings.toml [backup] / [log]).
    - Starts the emulator if no device is attached, waits for the boot to finish,
      then launches bg.stefan.loa.
    - tools/stop.ps1 stops the server again (pid in data/server.pid).

    -FreshWorld starts a new world for real play: after a confirm prompt it moves
    data/player.db into data/backups/player-before-fresh-world-<stamp>.db (kept for
    good, never pruned) and runs `adb shell pm clear bg.stefan.loa`, which wipes the
    client-side flags a used emulator keeps per player id + district (merchant
    isCome/isMeet, shen*, ENTER_NEXT_LEVEL, First_RedPack*, line-ups ...).
    The prompt also reads a piped answer (`echo YES | ... -FreshWorld`); -Yes skips
    it for scripts.

    Windows PowerShell 5.1 compatible.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File tools\play.ps1
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File tools\play.ps1 -FreshWorld
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File tools\play.ps1 -FreshWorld -Yes
#>
[CmdletBinding()]
param(
    [switch]$FreshWorld,
    [switch]$Yes
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Package = 'bg.stefan.loa'
$Avd = 'LOA_API30'
$PidFile = Join-Path $Root 'data\server.pid'
$LogDir = Join-Path $Root 'data\logs'
$BackupDir = Join-Path $Root 'data\backups'
$Db = Join-Path $Root 'data\player.db'

function Find-Sdk {
    foreach ($candidate in @($env:ANDROID_HOME, $env:ANDROID_SDK_ROOT,
                             (Join-Path $env:LOCALAPPDATA 'Android\Sdk'))) {
        if ($candidate -and (Test-Path (Join-Path $candidate 'platform-tools\adb.exe'))) {
            return $candidate
        }
    }
    throw 'Android SDK not found: set ANDROID_HOME (dev-loop.md uses %LOCALAPPDATA%\Android\Sdk).'
}

function Test-ServerRunning {
    if (-not (Test-Path $PidFile)) { return $false }
    $serverPid = [int](Get-Content $PidFile -Raw).Trim()
    # A stale pid can be reused by an unrelated program; only py/python counts.
    $proc = Get-Process -Id $serverPid -ErrorAction SilentlyContinue
    return [bool]($proc -and $proc.ProcessName -match '^(py|python)$')
}

function Read-Answer([string]$Question) {
    # N-05: on redirected stdin Read-Host does not print the prompt, so print it and
    # read the piped line directly; a console keeps Read-Host.
    if (-not [Console]::IsInputRedirected) { return Read-Host $Question }
    Write-Host "${Question}: " -NoNewline
    $line = [Console]::In.ReadLine()
    $answer = if ($null -eq $line) { '' } else { $line.Trim() }
    Write-Host $answer
    return $answer
}

$Sdk = Find-Sdk
$Adb = Join-Path $Sdk 'platform-tools\adb.exe'
$Emulator = Join-Path $Sdk 'emulator\emulator.exe'

function Test-DeviceAttached {
    $lines = & $Adb devices | Select-Object -Skip 1 | Where-Object { $_ -match '\tdevice$' }
    return [bool]$lines
}

function Wait-Boot {
    Write-Host 'Waiting for the emulator to boot ...'
    & $Adb wait-for-device | Out-Null
    while (((& $Adb shell getprop sys.boot_completed) -join '').Trim() -ne '1') {
        Start-Sleep -Seconds 3
    }
}

# --- 0. fresh-world confirm, before any adb call ------------------------------
# N-05: `adb shell` hands this script's stdin to the device, so a piped YES was
# swallowed by Wait-Boot before the prompt ran; ask first, while stdin is untouched.
if ($FreshWorld) {
    if (Test-ServerRunning) {
        throw 'The server is running; stop it first with tools\stop.ps1.'
    }
    if ($Yes) {
        $answer = 'YES'
    } else {
        $answer = Read-Answer ('Start a NEW world? data\player.db is moved into data\backups and the ' +
                               'app data on the emulator is cleared. Type YES to continue')
    }
    if ($answer -cne 'YES') {
        Write-Host 'Cancelled, nothing changed.'
        exit 1
    }
}

# --- 1. emulator (FreshWorld needs adb, so the device comes first) -------------
if (Test-DeviceAttached) {
    Write-Host 'Emulator already running.'
} else {
    Write-Host "Starting emulator $Avd ..."
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    Start-Process -FilePath $Emulator -ArgumentList '-avd', $Avd, '-no-snapshot-load' `
        -RedirectStandardOutput (Join-Path $LogDir 'emulator.out.log') `
        -RedirectStandardError (Join-Path $LogDir 'emulator.err.log') -WindowStyle Hidden
}
Wait-Boot

# --- 2. fresh world (optional, confirmed in step 0) ----------------------------
if ($FreshWorld) {
    New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
    if (Test-Path $Db) {
        $stamp = Get-Date -Format 'yyyy-MM-dd-HHmm'
        $aside = Join-Path $BackupDir "player-before-fresh-world-$stamp.db"
        Move-Item -LiteralPath $Db -Destination $aside
        foreach ($side in @('-wal', '-shm', '-journal')) {
            if (Test-Path "$Db$side") { Move-Item -LiteralPath "$Db$side" -Destination "$aside$side" }
        }
        Write-Host "Old world moved to $aside"
    }
    & $Adb shell pm clear $Package
}

# --- 3. server -----------------------------------------------------------------
if (Test-ServerRunning) {
    Write-Host "Server already running (pid $((Get-Content $PidFile -Raw).Trim()))."
} else {
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    # N-06: one console log pair per start; a date-only name was overwritten by a second start.
    $date = Get-Date -Format 'yyyy-MM-dd-HHmmss'
    $server = Start-Process -FilePath 'py' -ArgumentList '-3.14', '-m', 'server' `
        -WorkingDirectory $Root -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $LogDir "console-$date.out.log") `
        -RedirectStandardError (Join-Path $LogDir "console-$date.err.log")
    Set-Content -Path $PidFile -Value $server.Id -Encoding ASCII
    Start-Sleep -Seconds 3
    if ($server.HasExited) {
        Remove-Item $PidFile -ErrorAction SilentlyContinue
        throw "The server stopped at once; read $(Join-Path $LogDir "console-$date.err.log")"
    }
    Write-Host "Server started (pid $($server.Id))."
}

# --- 4. game -------------------------------------------------------------------
& $Adb shell am start -n "$Package/.GameActivity" | Out-Null
Write-Host ''
Write-Host 'Game launched. Have fun.'
Write-Host "  Server log : $LogDir\server-<date>.log (console output: console-<date>-<HHmmss>.*.log)"
Write-Host "  Save       : $Db"
Write-Host "  Backups    : $BackupDir"
Write-Host '  Stop with  : powershell -ExecutionPolicy Bypass -File tools\stop.ps1'
