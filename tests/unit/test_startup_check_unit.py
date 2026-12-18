"""Start-up check (13 Dec). The script runs in Windows PowerShell, so these tests check its files, not its run."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "app" / "startup_check.ps1"
BAT = ROOT / "Start App.bat"


def test_every_package_in_requirements_is_checked():
    wanted = {l.strip().lower() for l in (ROOT / "requirements.txt").read_text().splitlines() if l.strip()}
    block = re.search(r"\$Packages = \[ordered\]@\{(.*?)\}", SCRIPT.read_text()).group(1)
    checked = {k.lower() for k in re.findall(r'"([\w.-]+)" =', block)}
    assert checked == wanted


def test_files_are_plain_ascii_with_windows_line_endings():
    for f in (SCRIPT, BAT):
        data = f.read_bytes()
        assert data.isascii()                                   # Windows PowerShell 5.1 misreads other characters
        assert data.count(b"\n") == data.count(b"\r\n")


def test_launcher_runs_the_check_first_time_and_after_a_failed_start():
    bat = BAT.read_text()
    assert 'if not exist "user\\setup-ok.txt" goto check' in bat
    assert "app\\startup_check.ps1" in bat and "if errorlevel 1 exit /b 1" in bat        # check failed: close
    failed = bat.split(":failed", 1)[1]
    assert 'del "user\\setup-ok.txt"' in failed                                          # check again next time


def test_nothing_is_installed_before_asking():
    text = SCRIPT.read_text()
    ask = text.index("if (-not (Ask $text))")
    for install in ("winget install --id", "& $python.Path -m pip install", "& $python.Path -m ensurepip"):
        assert text.index(install) > ask
    assert text.count("exit 1") == 1 and "function Close-App" in text                     # every failure closes
