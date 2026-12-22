import subprocess
import sys

import pytest

from kolibri.utils.system import get_fd_limit
from kolibri.utils.system import process_arguments


def test_get_fd_limit():
    limit = get_fd_limit()
    assert limit is not None
    assert limit > 0


def test_process_arguments_returns_each_argument_of_another_process_whole():
    script = "import time; print(flush=True); time.sleep(60)"
    with subprocess.Popen(
        [sys.executable, "-c", script, "an argument with spaces"],
        stdout=subprocess.PIPE,
    ) as process:
        try:
            process.stdout.readline()
            assert process_arguments(process.pid)[-3:] == [
                "-c",
                script,
                "an argument with spaces",
            ]
        finally:
            process.kill()


def test_process_arguments_of_an_exited_process_raises_oserror():
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    pid = process.pid
    # On Windows, the handle Popen holds keeps an exited process queryable.
    del process

    with pytest.raises(OSError):
        process_arguments(pid)
