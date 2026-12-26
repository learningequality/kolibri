"""macOS platform implementation of `Process.create_time` only."""

import ctypes
import os

from kolibri.utils.pskolibri.common import NoSuchProcess

CTL_KERN = 1
KERN_PROC = 14
KERN_PROC_PID = 1
KINFO_PROC_SIZE = 648

libc = ctypes.CDLL(None, use_errno=True)


class timeval(ctypes.Structure):
    _fields_ = [("tv_sec", ctypes.c_long), ("tv_usec", ctypes.c_int)]


class Process:
    __slots__ = ["pid"]

    def __init__(self, pid):
        self.pid = pid

    def create_time(self):
        mib = (ctypes.c_int * 4)(CTL_KERN, KERN_PROC, KERN_PROC_PID, self.pid)
        info = ctypes.create_string_buffer(KINFO_PROC_SIZE)
        size = ctypes.c_size_t(KINFO_PROC_SIZE)
        if libc.sysctl(mib, 4, info, ctypes.byref(size), None, ctypes.c_size_t(0)) != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
        # sysctl succeeds with no data when the process does not exist.
        if not size.value:
            raise NoSuchProcess()
        # struct kinfo_proc begins with the process's start time.
        start = timeval.from_buffer(info)
        return start.tv_sec + start.tv_usec / 1e6
