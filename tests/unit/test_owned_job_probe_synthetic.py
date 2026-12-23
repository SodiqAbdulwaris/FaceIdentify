"""One owned suspended child; synthetic job-object feasibility, not a production boundary."""

import ctypes as c
import subprocess
import sys
import time
from ctypes import wintypes as w
from pathlib import Path
from typing import Any

import pytest


@pytest.mark.skipif(sys.platform != "win32", reason="Windows job object probe")
def test_owned_suspended_child_job_kill_on_close(tmp_path: Path) -> None:
    windows: Any = c
    k = windows.WinDLL("kernel32", use_last_error=True)

    class IO(c.Structure):
        _fields_ = [(x, c.c_uint64) for x in ("rc", "wc", "oc", "rb", "wb", "ob")]

    class BASIC(c.Structure):
        _fields_ = [
            ("pt", c.c_int64),
            ("jt", c.c_int64),
            ("flags", w.DWORD),
            ("minws", c.c_size_t),
            ("maxws", c.c_size_t),
            ("active", w.DWORD),
            ("affinity", c.c_size_t),
            ("priority", w.DWORD),
            ("schedule", w.DWORD),
        ]

    class EXT(c.Structure):
        _fields_ = [
            ("basic", BASIC),
            ("io", IO),
            ("pmem", c.c_size_t),
            ("jmem", c.c_size_t),
            ("peakp", c.c_size_t),
            ("peakj", c.c_size_t),
        ]

    class START(c.Structure):
        _fields_ = [
            ("cb", w.DWORD),
            ("reserved", w.LPWSTR),
            ("desktop", w.LPWSTR),
            ("title", w.LPWSTR),
            ("x", w.DWORD),
            ("y", w.DWORD),
            ("xs", w.DWORD),
            ("ys", w.DWORD),
            ("xc", w.DWORD),
            ("yc", w.DWORD),
            ("fill", w.DWORD),
            ("flags", w.DWORD),
            ("show", w.WORD),
            ("reserved2", w.WORD),
            ("bytes", c.POINTER(c.c_byte)),
            ("stdin", w.HANDLE),
            ("stdout", w.HANDLE),
            ("stderr", w.HANDLE),
        ]

    class PROC(c.Structure):
        _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

    k.CreateJobObjectW.argtypes = (w.LPVOID, w.LPCWSTR)
    k.CreateJobObjectW.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = (w.HANDLE, c.c_int, w.LPVOID, w.DWORD)
    k.SetInformationJobObject.restype = w.BOOL
    k.CreateProcessW.argtypes = (
        w.LPCWSTR,
        w.LPWSTR,
        w.LPVOID,
        w.LPVOID,
        w.BOOL,
        w.DWORD,
        w.LPVOID,
        w.LPCWSTR,
        c.POINTER(START),
        c.POINTER(PROC),
    )
    k.CreateProcessW.restype = w.BOOL
    k.AssignProcessToJobObject.argtypes = (w.HANDLE, w.HANDLE)
    k.AssignProcessToJobObject.restype = w.BOOL
    k.ResumeThread.argtypes = (w.HANDLE,)
    k.ResumeThread.restype = w.DWORD
    k.CloseHandle.argtypes = (w.HANDLE,)
    k.CloseHandle.restype = w.BOOL
    k.TerminateProcess.argtypes = (w.HANDLE, w.UINT)
    k.TerminateProcess.restype = w.BOOL
    k.WaitForSingleObject.argtypes = (w.HANDLE, w.DWORD)
    k.WaitForSingleObject.restype = w.DWORD
    job = k.CreateJobObjectW(None, None)
    if not job:
        raise windows.WinError(windows.get_last_error())
    info = PROC()
    try:
        limits = EXT()
        limits.basic.flags = 0x2000
        if not k.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits)):
            raise windows.WinError(windows.get_last_error())
        start = START()
        start.cb = c.sizeof(start)
        executable = getattr(sys, "_base_executable", sys.executable)
        marker = tmp_path / "synthetic-owned-child-ready"
        code = (
            "import pathlib,sys,time; "
            "pathlib.Path(sys.argv[1]).write_bytes(b'ready'); time.sleep(60)"
        )
        cmd = c.create_unicode_buffer(
            subprocess.list2cmdline([executable, "-c", code, str(marker)])
        )
        if not k.CreateProcessW(
            executable,
            cmd,
            None,
            None,
            False,
            0x4 | 0x08000000,
            None,
            None,
            c.byref(start),
            c.byref(info),
        ):
            raise windows.WinError(windows.get_last_error())
        if not k.AssignProcessToJobObject(job, info.process):
            raise windows.WinError(windows.get_last_error())
        if k.ResumeThread(info.thread) == 0xFFFFFFFF:
            raise windows.WinError(windows.get_last_error())
        deadline = time.monotonic() + 10
        while not marker.exists() and time.monotonic() < deadline:
            if k.WaitForSingleObject(info.process, 0) != 0x102:
                raise RuntimeError("owned child exited before readiness")
            time.sleep(0.02)
        if not marker.is_file() or marker.read_bytes() != b"ready":
            raise RuntimeError("owned child did not signal readiness within 10 seconds")
        if k.WaitForSingleObject(info.process, 0) != 0x102:
            raise RuntimeError("owned child was not alive before job close")
        if not k.CloseHandle(job):
            raise windows.WinError(windows.get_last_error())
        job = None
        if k.WaitForSingleObject(info.process, 5000) != 0:
            raise RuntimeError("owned child did not signal termination within 5 seconds")
    finally:
        failures = []
        if job and not k.CloseHandle(job):
            failures.append("job handle close failed")
        if info.process:
            if k.WaitForSingleObject(info.process, 0) != 0:
                terminated = k.TerminateProcess(info.process, 1)
                if not terminated and k.WaitForSingleObject(info.process, 0) != 0:
                    failures.append("owned process termination request failed")
                if k.WaitForSingleObject(info.process, 5000) != 0:
                    failures.append("owned process termination not confirmed within 5 seconds")
            if not k.CloseHandle(info.process):
                failures.append("process handle close failed")
        if info.thread and not k.CloseHandle(info.thread):
            failures.append("thread handle close failed")
        if failures:
            raise RuntimeError("; ".join(failures))
