import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run_cli(*args):
    return subprocess.run(
        [sys.executable, "main.py", *args],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )


def test_cli_validate_drift_exits_1():
    proc = _run_cli("validate", "--spec", "data/specs/case_01.yaml",
                    "--code", "data/services/case_01.py")
    assert proc.returncode == 1
    assert "MISSING_REQUIRED_PARAM" in proc.stdout


def test_cli_validate_clean_exits_0():
    proc = _run_cli("validate", "--spec", "data/specs/case_08.yaml",
                    "--code", "data/services/case_08.py")
    assert proc.returncode == 0
    assert "Violations found: 0" in proc.stdout


def test_cli_validate_missing_file_exits_2():
    proc = _run_cli("validate", "--spec", "data/specs/nope.yaml",
                    "--code", "data/services/case_08.py")
    assert proc.returncode == 2


def test_cli_validate_llm_without_key_exits_2():
    env = {k: v for k, v in os.environ.items() if k != "GROQ_API_KEY"}
    proc = subprocess.run(
        [sys.executable, "main.py", "validate", "--spec", "data/specs/case_08.yaml",
         "--code", "data/services/case_08.py", "--llm"],
        cwd=ROOT, capture_output=True, text=True, timeout=60, env=env,
    )
    assert proc.returncode == 2
    assert "GROQ_API_KEY" in proc.stderr


def test_cli_help_lists_commands():
    proc = _run_cli("--help")
    assert proc.returncode == 0
    for command in ("validate", "evaluate", "baseline", "compare"):
        assert command in proc.stdout
