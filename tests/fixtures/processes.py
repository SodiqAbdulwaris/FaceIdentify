"""Real subprocesses for the tests that must kill something (architecture 25.13).

A process that is killed gets no chance to tidy up, which is the point. On Windows the virtual
environment's `python.exe` is a launcher that starts the real interpreter as a child, so killing
only the process we started would leave the one that does the work (and holds any lock) running:
the whole tree is killed.
"""

import ctypes
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend.infrastructure.storage.library_lock import LibraryLock, LibraryLockedError

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SYNCHRONIZE, WAIT_OBJECT_0, ERROR_INVALID_PARAMETER = 0x100000, 0, 87


def kill_tree(process: subprocess.Popen[str]) -> None:
    """Kill the process and everything it started; a process that is already gone is fine.

    A virtual environment's `python.exe` only starts the real one, which ends a moment after it: so
    every process taskkill names (the first number of a line) is waited for."""
    if sys.platform == "win32":
        killed = subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, text=True
        )
        for pid in re.findall(r"^\D*(\d+)", killed.stdout, re.MULTILINE):
            assert wait_until_gone(int(pid)), f"process {pid} did not end"
    else:  # pragma: no cover - the suite runs on Windows
        process.kill()
    process.wait(timeout=30)


def close_streams(process: subprocess.Popen[str]) -> None:
    for stream in (process.stdin, process.stdout, process.stderr):
        if stream is not None:
            stream.close()


def start_until(script: str, *arguments: str, ready: str) -> subprocess.Popen[str]:
    """Run `python -c script arguments` from the repository root and wait until it prints `ready`.
    Whatever goes wrong while starting it (a crash, a hang past 60 seconds, another first line), the
    process does not outlive the test and the failure says what it printed."""
    process = subprocess.Popen(
        [sys.executable, "-c", script, *arguments],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        cwd=REPOSITORY_ROOT,
    )  # fmt: skip
    assert process.stdout is not None
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        line = pool.submit(process.stdout.readline).result(timeout=60)
        if line.strip() != ready:
            kill_tree(process)  # (so reading what it said cannot block)
            said = process.stdout.read()  # (error output is merged into it, so nothing blocks)
            raise AssertionError(f"expected {ready!r}, got {line!r}; then: {said}")
    except BaseException:
        kill_tree(process)  # first: the reader thread is waiting on this process's output
        pool.shutdown(wait=False)
        close_streams(process)
        raise
    pool.shutdown(wait=False)
    return process


def acquire_soon(root: Path, seconds: float = 10) -> None:
    """Take and release the library lock, allowing a just-killed holder's lock a moment to go: the
    operating system releases it after `TerminateProcess`, which is not instantaneous."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            with LibraryLock(root):
                return
        except LibraryLockedError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


def process_alive(pid: int) -> bool:
    """Whether a process with this id is running (Windows: a handle that is not yet signalled)."""
    if sys.platform != "win32":  # pragma: no cover - the suite runs on Windows
        raise NotImplementedError
    else:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            # No such process. Any other refusal means that there is one.
            return ctypes.get_last_error() != ERROR_INVALID_PARAMETER
        try:
            return bool(kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) != WAIT_OBJECT_0)
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))


def wait_until_gone(pid: int, seconds: float = 30) -> bool:
    """True once the process has ended, waiting up to `seconds` for it."""
    deadline = time.monotonic() + seconds
    while process_alive(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True
