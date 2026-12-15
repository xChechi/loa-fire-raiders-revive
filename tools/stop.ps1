<#
.SYNOPSIS
    Stop the LOA server that tools/play.ps1 started (pid in data/server.pid).
    The emulator is left running. Windows PowerShell 5.1 compatible.

.DESCRIPTION
    Run 39 N39-01: `taskkill /PID <pid> /T` also killed the emulator. /T walks
    the recorded parent pid, and qemu's parent (the emulator launcher) had
    exited, so its pid number could be reused by py.exe. The tree is now built
    here: only py/python processes, each started no earlier than its parent,
    and never an emulator, qemu or adb process. Each one is stopped by its
    own pid.
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$PidFile = Join-Path $Root 'data\server.pid'

function Select-ServerTree($Procs, [int]$RootPid) {
    # $Procs: objects with ProcessId, ParentProcessId, Name, CreationDate.
    # Returns the pids to stop, children before their parent.
    $never = '^(emulator|qemu|adb|crashpad_handler|netsimd)'
    $wanted = '^(py|python|pythonw)(\.exe)?$'
    $byPid = @{}
    foreach ($p in $Procs) { $byPid[[int]$p.ProcessId] = $p }
    $root = $byPid[$RootPid]
    if ($null -eq $root -or $root.Name -notmatch $wanted) { return @() }
    $out = New-Object System.Collections.ArrayList
    $queue = New-Object System.Collections.Queue
    $queue.Enqueue($root)
    while ($queue.Count -gt 0) {
        $parent = $queue.Dequeue()
        foreach ($p in $Procs) {
            if ([int]$p.ParentProcessId -ne [int]$parent.ProcessId) { continue }
            if ([int]$p.ProcessId -eq [int]$parent.ProcessId) { continue }
            # A real child starts after its parent; an older one only has a
            # reused parent pid (N39-01).
            if ($p.CreationDate -lt $parent.CreationDate) { continue }
            if ($p.Name -match $never -or $p.Name -notmatch $wanted) { continue }
            if ($out -contains [int]$p.ProcessId) { continue }
            $queue.Enqueue($p)
            [void]$out.Insert(0, [int]$p.ProcessId)
        }
    }
    [void]$out.Add([int]$root.ProcessId)
    return @($out)
}

if (-not (Test-Path $PidFile)) {
    Write-Host 'No data\server.pid: no server started by play.ps1.'
    exit 0
}
$serverPid = [int](Get-Content $PidFile -Raw).Trim()
$procs = Get-CimInstance Win32_Process |
    Select-Object ProcessId, ParentProcessId, Name, CreationDate
$tree = @(Select-ServerTree $procs $serverPid)
if ($tree.Count -gt 0) {
    # py.exe is a launcher; its python.exe child holds the port, so both go.
    foreach ($id in $tree) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    Write-Host "Server stopped (pid $serverPid; stopped $($tree -join ', '))."
} else {
    Write-Host "Server pid $serverPid was not running."
}
Remove-Item $PidFile -ErrorAction SilentlyContinue
