<#
.SYNOPSIS
    Stop the LOA server that tools/play.ps1 started (pid in data/server.pid).
    The emulator is left running. Windows PowerShell 5.1 compatible.
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$PidFile = Join-Path $Root 'data\server.pid'

if (-not (Test-Path $PidFile)) {
    Write-Host 'No data\server.pid: no server started by play.ps1.'
    exit 0
}
$serverPid = [int](Get-Content $PidFile -Raw).Trim()
$proc = Get-Process -Id $serverPid -ErrorAction SilentlyContinue
if ($proc -and $proc.ProcessName -match '^(py|python)$') {
    # py.exe is a launcher; its python.exe child holds the port, so stop the tree.
    & taskkill.exe /PID $serverPid /T /F | Out-Null
    Write-Host "Server stopped (pid $serverPid)."
} else {
    Write-Host "Server pid $serverPid was not running."
}
Remove-Item $PidFile -ErrorAction SilentlyContinue
