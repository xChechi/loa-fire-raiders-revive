"""tools/stop.ps1 (run 39 N39-01): the server's own py/python tree is stopped,
never an emulator/qemu/adb process whose recorded parent pid was reused.
The selection function runs on made-up process lists; nothing is killed."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STOP = Path("tools/stop.ps1")
POWERSHELL = shutil.which("powershell")


def _function() -> str:
    src = STOP.read_text(encoding="utf-8")
    m = re.search(r"^function Select-ServerTree\b.*?^\}\n", src, re.S | re.M)
    assert m, "Select-ServerTree not found in stop.ps1"
    return m.group(0)


def _select(procs, root, tmp_path) -> list[int]:
    rows = ";".join(
        "[pscustomobject]@{ProcessId=%d; ParentProcessId=%d; Name='%s'; "
        "CreationDate=[datetime]'2026-12-15T%s'}" % p for p in procs)
    script = tmp_path / "probe.ps1"
    script.write_text(
        _function() + f"$procs = @({rows})\n"
        f"ConvertTo-Json -Compress @(Select-ServerTree $procs {root})\n",
        encoding="utf-8")
    out = subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip() or "[]")
    return got if isinstance(got, list) else [got]


pytestmark = pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell not on PATH")


def test_the_launcher_and_its_python_child_are_stopped_child_first(tmp_path) -> None:
    procs = [
        (100, 1, "py.exe", "10:00:00"),
        (101, 100, "python.exe", "10:00:01"),
    ]
    assert _select(procs, 100, tmp_path) == [101, 100]


def test_qemu_with_a_reused_parent_pid_is_never_stopped(tmp_path) -> None:
    """N39-01: qemu (started 09:00 by an emulator launcher, pid 100, that
    exited) still names 100 as its parent when py.exe gets pid 100 at 10:00."""
    procs = [
        (100, 1, "py.exe", "10:00:00"),
        (101, 100, "python.exe", "10:00:01"),
        (200, 100, "qemu-system-x86_64.exe", "09:00:00"),
        (201, 200, "qemu-system-x86_64-headless.exe", "09:00:01"),
    ]
    assert _select(procs, 100, tmp_path) == [101, 100]


def test_an_emulator_or_adb_child_is_skipped_even_if_younger(tmp_path) -> None:
    procs = [
        (100, 1, "py.exe", "10:00:00"),
        (101, 100, "python.exe", "10:00:01"),
        (300, 100, "emulator.exe", "10:05:00"),
        (301, 101, "adb.exe", "10:05:00"),
    ]
    assert _select(procs, 100, tmp_path) == [101, 100]


def test_a_pid_that_is_no_longer_python_stops_nothing(tmp_path) -> None:
    procs = [(100, 1, "emulator.exe", "10:00:00"), (101, 100, "python.exe", "10:00:01")]
    assert _select(procs, 100, tmp_path) == []
    assert _select(procs, 999, tmp_path) == []


def test_stop_ps1_no_longer_uses_taskkill_tree() -> None:
    src = STOP.read_text(encoding="utf-8")
    assert "& taskkill" not in src.lower()
    assert "Stop-Process -Id $id" in src


def test_stop_ps1_parses() -> None:
    cmd = (
        "$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile("
        f"'{STOP.resolve()}', [ref]$null, [ref]$e); $e.Count"
    )
    out = subprocess.run([POWERSHELL, "-NoProfile", "-Command", cmd],
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "0", out.stdout + out.stderr
