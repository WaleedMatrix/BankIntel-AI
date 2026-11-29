"""Cross-platform process resident-memory observations for local model studies."""

import ctypes
import importlib
import os
from pathlib import Path


def _peak(pid: int) -> int | None:
    if os.name != "nt":
        try:
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) * 1024
        except OSError:
            return None
        return None
    windows = importlib.import_module("ctypes")
    library = windows.WinDLL("kernel32")
    library.OpenProcess.restype = ctypes.c_void_p
    handle = library.OpenProcess(0x0410, False, pid)
    if not handle:
        return None

    class Memory(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_ulong),
            ("faults", ctypes.c_ulong),
            *(
                (name, ctypes.c_size_t)
                for name in (
                    "peak",
                    "working",
                    "quota_peak_paged",
                    "quota_paged",
                    "quota_peak_nonpaged",
                    "quota_nonpaged",
                    "pagefile",
                    "peak_pagefile",
                )
            ),
        ]

    memory = Memory()
    memory.size = ctypes.sizeof(memory)
    try:
        status = windows.WinDLL("psapi").GetProcessMemoryInfo(
            ctypes.c_void_p(handle), ctypes.byref(memory), memory.size
        )
        return int(memory.peak) if status else None
    finally:
        library.CloseHandle(ctypes.c_void_p(handle))
