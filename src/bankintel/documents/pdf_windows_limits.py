"""Apply a private Windows Job Object limit before parsing PDF bytes."""

import ctypes
import sys
from ctypes import wintypes

_SIZE = ctypes.c_size_t
_QWORD = ctypes.c_uint64


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("per_process_time", ctypes.c_int64),
        ("per_job_time", ctypes.c_int64),
        ("flags", wintypes.DWORD),
        ("min_working_set", _SIZE),
        ("max_working_set", _SIZE),
        ("active_process_limit", wintypes.DWORD),
        ("affinity", _SIZE),
        ("priority_class", wintypes.DWORD),
        ("scheduling_class", wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("basic", _BasicLimits),
        ("io_counters", _QWORD * 6),
        ("process_memory_limit", _SIZE),
        ("job_memory_limit", _SIZE),
        ("peak_process_memory", _SIZE),
        ("peak_job_memory", _SIZE),
    ]


class _MemoryCounters(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("page_faults", wintypes.DWORD),
        ("peak_working_set", _SIZE),
        ("other_counters", _SIZE * 7),
    ]


def _dll(name: str) -> ctypes.CDLL:
    if sys.platform == "win32":
        return ctypes.WinDLL(name, use_last_error=True)
    raise OSError("Windows Job Objects require Windows")


def _windows_error() -> OSError:
    if sys.platform == "win32":
        return ctypes.WinError(ctypes.get_last_error())
    return OSError("Windows Job Objects require Windows")


def _kernel() -> ctypes.CDLL:
    kernel = _dll("kernel32")
    kernel.GetCurrentProcess.argtypes = ()
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    return kernel


def apply_process_memory_limit(limit: int) -> None:
    kernel = _kernel()
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise _windows_error()
    try:
        bounds = _ExtendedLimits()
        bounds.basic.flags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
        bounds.process_memory_limit = limit
        if not kernel.SetInformationJobObject(job, 9, ctypes.byref(bounds), ctypes.sizeof(bounds)):
            raise _windows_error()
        if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
            raise _windows_error()
    finally:
        kernel.CloseHandle(job)


def peak_working_set() -> int | None:
    psapi = _dll("psapi")
    psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
    counters = _MemoryCounters()
    counters.size = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(
        _kernel().GetCurrentProcess(), ctypes.byref(counters), counters.size
    ):
        return None
    return int(counters.peak_working_set)
