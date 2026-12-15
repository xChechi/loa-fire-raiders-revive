"""tools/play.ps1: the -FreshWorld confirm reads a piped answer (N-05) and -Yes skips it."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

PLAY = Path("tools/play.ps1")
POWERSHELL = shutil.which("powershell")


def _read_answer_function() -> str:
    src = PLAY.read_text(encoding="utf-8")
    m = re.search(r"^function Read-Answer\b.*?^\}\n", src, re.S | re.M)
    assert m, "Read-Answer not found in play.ps1"
    return m.group(0)


def _run(script: str, stdin: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "probe.ps1"
    path.write_text(script, encoding="utf-8")
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path)],
        input=stdin, capture_output=True, text=True, timeout=60,
    )


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell not on PATH")
def test_piped_yes_is_read_and_the_prompt_is_printed(tmp_path: Path) -> None:
    script = _read_answer_function() + "$a = Read-Answer 'Type YES'\nWrite-Output \"ANSWER=[$a]\"\n"
    out = _run(script, "YES\n", tmp_path)
    assert out.returncode == 0, out.stderr
    assert "Type YES: YES" in out.stdout
    assert "ANSWER=[YES]" in out.stdout


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell not on PATH")
def test_empty_piped_stdin_answers_empty(tmp_path: Path) -> None:
    script = _read_answer_function() + "$a = Read-Answer 'Type YES'\nWrite-Output \"ANSWER=[$a]\"\n"
    out = _run(script, "", tmp_path)
    assert out.returncode == 0, out.stderr
    assert "ANSWER=[]" in out.stdout


def test_yes_switch_skips_the_prompt() -> None:
    src = PLAY.read_text(encoding="utf-8")
    assert re.search(r"\[switch\]\$Yes\b", src)
    assert re.search(r"if \(\$Yes\) \{\s*\$answer = 'YES'", src)


def test_the_confirm_runs_before_any_adb_call() -> None:
    # N-05: `adb shell getprop` in Wait-Boot read the piped YES off stdin.
    src = PLAY.read_text(encoding="utf-8")
    confirm = src.index("$answer = Read-Answer (")
    assert confirm < src.index("\nif (Test-DeviceAttached) {")
    assert confirm < src.index("\nWait-Boot\n")


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell not on PATH")
def test_play_ps1_parses() -> None:
    cmd = (
        "$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile("
        f"'{PLAY.resolve()}', [ref]$null, [ref]$e); $e.Count"
    )
    out = subprocess.run([POWERSHELL, "-NoProfile", "-Command", cmd],
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "0", out.stdout + out.stderr
