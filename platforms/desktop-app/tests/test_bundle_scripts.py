import os
import subprocess
import sys
from pathlib import Path

import pytest

import kolibri

DESKTOP_APP = Path(__file__).resolve().parents[1]
COMMAND_SCRIPT = DESKTOP_APP / "src/kolibri_app/kolibri_command.py"
RUN_HOOK_THEN_WRITE = """
import runpy, sys
runpy.run_path(sys.argv[1])
print("to stdout")
print("to stderr", file=sys.stderr)
"""


def run_python(args, kolibri_home):
    python_path = [str(DESKTOP_APP / "src"), str(DESKTOP_APP.parents[1])]
    return subprocess.run(
        [sys.executable, "-W", "ignore", *map(str, args)],
        env={
            **os.environ,
            "KOLIBRI_HOME": str(kolibri_home),
            "PYTHONPATH": os.pathsep.join(python_path),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


@pytest.mark.parametrize(
    "hook, stdout, stderr",
    [
        ("pyi_rth_kolibri.py", "to stdout\n", "to stderr\n"),
        ("pyi_rth_no_console.py", "", ""),
    ],
)
def test_only_the_no_console_hook_silences_output(hook, stdout, stderr, tmp_path):
    result = run_python(
        ["-c", RUN_HOOK_THEN_WRITE, DESKTOP_APP / "hooks" / hook], tmp_path
    )

    assert result.returncode == 0
    assert result.stdout == stdout
    assert result.stderr == stderr


def test_command_script_runs_the_desktop_command(tmp_path):
    result = run_python([COMMAND_SCRIPT, "stop"], tmp_path)

    assert result.returncode == 1
    assert "Use the Kolibri app" in result.stderr


@pytest.mark.parametrize(
    "args, code, text",
    [
        (["status"], 1, "Stopped (1)"),
        (["manage", "help", "--skip-update"], 0, "deletefacility"),
    ],
)
def test_command_is_not_blocked(args, code, text, tmp_path):
    (tmp_path / ".data_version").write_text(kolibri.__version__)

    result = run_python([COMMAND_SCRIPT, *args], tmp_path)

    assert result.returncode == code
    assert text in result.stdout + result.stderr
