"""
Utilities for local system calls, everything here is cross-platform.

become_daemon was originally taken from Django:
https://github.com/django/django/commit/5836a5771f2aefca83349b111f4191d6485af1d5#diff-f7d80be2ccf77f4f009d08dcac4b7736

We might want to refactor this into:

system/__init__.py
system/posix.py
system/windows.py

etc..
"""

import ctypes
import errno
import logging
import os
import shutil
import subprocess
import sys

from django.db import connections

from .conf import KOLIBRI_HOME
from .conf import OPTIONS

logger = logging.getLogger(__name__)


def _posix_pid_exists(pid):
    """Check whether PID exists in the current process table."""
    if pid < 0:
        return False
    try:
        # Send signal 0, this is harmless
        os.kill(pid, 0)
    except OSError as e:
        return e.errno == errno.EPERM
    else:
        return True


def _windows_pid_exists(pid):
    kernel32 = ctypes.windll.kernel32
    SYNCHRONIZE = 0x100000

    process = kernel32.OpenProcess(SYNCHRONIZE, 0, pid)
    if process != 0:
        kernel32.CloseHandle(process)
        return True
    return False


def _procfs_process_command_line(pid):
    with open(f"/proc/{pid}/cmdline", "rb") as f:
        return f.read().replace(b"\0", b" ").decode("utf-8", "replace")


def _ps_process_command_line(pid):
    result = subprocess.run(
        ["ps", "-p", str(pid), "-o", "command="],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        universal_newlines=True,
    )
    if result.returncode != 0:
        raise ProcessLookupError(errno.ESRCH, os.strerror(errno.ESRCH), pid)
    return result.stdout


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [
        ("Length", ctypes.c_ushort),
        ("MaximumLength", ctypes.c_ushort),
        ("Buffer", ctypes.c_void_p),
    ]


def _windows_process_command_line(pid):
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    # Windows 8.1+; older versions return STATUS_INVALID_INFO_CLASS.
    PROCESS_COMMAND_LINE_INFORMATION = 60

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = (ctypes.c_ulong, ctypes.c_long, ctypes.c_ulong)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtQueryInformationProcess.argtypes = (
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
    )
    ntdll.NtQueryInformationProcess.restype = ctypes.c_long

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = ctypes.c_ulong()
        ntdll.NtQueryInformationProcess(
            handle, PROCESS_COMMAND_LINE_INFORMATION, None, 0, ctypes.byref(size)
        )
        buffer = ctypes.create_string_buffer(size.value)
        status = ntdll.NtQueryInformationProcess(
            handle,
            PROCESS_COMMAND_LINE_INFORMATION,
            buffer,
            size,
            ctypes.byref(size),
        )
        if status != 0:
            raise OSError(
                f"NtQueryInformationProcess returned {status & 0xFFFFFFFF:#x}"
            )
        command_line = _UNICODE_STRING.from_buffer(buffer)
        return ctypes.wstring_at(command_line.Buffer, command_line.Length // 2)
    finally:
        kernel32.CloseHandle(handle)


buffering = 1  # No unbuffered text I/O on Python 3 (#20815).


def _posix_become_daemon(
    our_home_dir=".", out_log="/dev/null", err_log="/dev/null", umask=0o022
):
    "Robustly turn into a UNIX daemon, running in our_home_dir."
    # First fork
    try:
        if os.fork() > 0:
            sys.exit(0)  # kill off parent
    except OSError as e:
        sys.stderr.write(f"fork #1 failed: ({e.errno}) {e.strerror}\n")
        sys.exit(1)
    os.setsid()
    os.chdir(our_home_dir)
    os.umask(umask)

    # Second fork
    try:
        if os.fork() > 0:
            os._exit(0)
    except OSError as e:
        sys.stderr.write(f"fork #2 failed: ({e.errno}) {e.strerror}\n")
        os._exit(1)
    if sys.platform != "darwin":  # This block breaks on OS X
        # Fix courtesy of https://github.com/serverdensity/python-daemon/blob/master/daemon.py#L94
        with open("/dev/null", encoding="utf-8") as si:
            os.dup2(si.fileno(), sys.stdin.fileno())
        # These back sys.stdout and sys.stderr for the life of the daemon.
        so = open(out_log, "a+", buffering, encoding="utf-8")  # noqa: SIM115
        se = open(err_log, "a+", buffering, encoding="utf-8")  # noqa: SIM115
        os.dup2(so.fileno(), sys.stdout.fileno())
        os.dup2(se.fileno(), sys.stderr.fileno())
        # Set custom file descriptors so that they get proper buffering.
        sys.stdout, sys.stderr = so, se


def _windows_become_daemon(our_home_dir=".", out_log=None, err_log=None, umask=0o022):
    """
    If we're not running under a POSIX system, just simulate the daemon
    mode by doing redirections and directory changing.
    """
    os.chdir(our_home_dir)
    os.umask(umask)
    sys.stdin.close()
    old_stderr = sys.stderr
    old_stdout = sys.stdout

    # These back sys.stderr and sys.stdout for the life of the process.
    if err_log:
        sys.stderr = open(err_log, "a", buffering, encoding="utf-8")  # noqa: SIM115
    else:
        sys.stderr = _WindowsNullDevice()
    if out_log:
        sys.stdout = open(out_log, "a", buffering, encoding="utf-8")  # noqa: SIM115
    else:
        sys.stdout = _WindowsNullDevice()

    # Redirect stderr and stdout
    os.dup2(sys.stderr.fileno(), old_stderr.fileno())
    os.dup2(sys.stdout.fileno(), old_stdout.fileno())

    old_stderr.flush()
    old_stdout.flush()


class _WindowsNullDevice:
    "A writeable object that writes to nowhere -- like /dev/null."

    def write(self, s):
        pass


def get_free_space(path=KOLIBRI_HOME):
    path = os.path.realpath(path)

    while path and not os.path.exists(path) and not os.path.isdir(path):
        path = os.path.dirname(
            path
        )  # look to parent if it doesn't exist or isn't a directory
    result = shutil.disk_usage(path).free

    return max(result - OPTIONS["Deployment"]["MINIMUM_DISK_SPACE"], 0)


_become_daemon_function = None


def become_daemon(**kwargs):
    # close all connections before forking, to avoid SQLite corruption:
    # https://www.sqlite.org/howtocorrupt.html#_carrying_an_open_database_connection_across_a_fork_
    connections.close_all()
    _become_daemon_function(**kwargs)


def _posix_get_fd_limit():
    """
    Determines the File Descriptor (FD) limit
    :return: int
    """
    # resource is POSIX-only.
    import resource  # noqa: PLC0415

    fd_soft_limit, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
    return fd_soft_limit


def _windows_get_fd_limit():
    """
    Determines the File Descriptor (FD) limit
    :return: int
    """
    # TODO: "determine" it
    return 512


# Utility functions
if os.name == "posix":
    pid_exists = _posix_pid_exists
    process_command_line = (
        _procfs_process_command_line
        if os.path.isdir("/proc/self")
        else _ps_process_command_line
    )
    get_fd_limit = _posix_get_fd_limit
    _become_daemon_function = _posix_become_daemon
else:
    pid_exists = _windows_pid_exists
    process_command_line = _windows_process_command_line
    get_fd_limit = _windows_get_fd_limit
    _become_daemon_function = _windows_become_daemon
