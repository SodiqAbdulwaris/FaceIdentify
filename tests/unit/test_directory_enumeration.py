"""The experimental enumerator sees only caller-provided temporary directories."""

import ctypes
import os
import runpy
import sys
from pathlib import Path
from typing import Any

import pytest

from backend.infrastructure.storage import directory_enumeration, local_handle

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows handle boundary")
windows_ctypes: Any = ctypes


def test_enumerates_multiple_buffers_and_keeps_parent_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = {f"image-{number:04}.jpg" for number in range(700)}
    for name in names:
        (tmp_path / name).touch()
    native: Any = directory_enumeration
    original = native._kernel32.GetFileInformationByHandleEx
    batches = 0

    def observe(*args: Any) -> int:
        nonlocal batches
        result = int(original(*args))
        batches += result
        return result

    monkeypatch.setattr(native._kernel32, "GetFileInformationByHandleEx", observe)
    with local_handle.open_local_file(tmp_path / "image-0000.jpg") as (_, parent):
        assert set(directory_enumeration.enumerate_names(parent)) == names
        assert batches > 1
        assert set(directory_enumeration.enumerate_names(parent)) == names
        with pytest.raises(PermissionError):
            os.rename(tmp_path, tmp_path.with_name(tmp_path.name + "-moved"))


def test_invalid_handle_is_an_error_not_an_empty_directory() -> None:
    with pytest.raises(OSError, match=r"\[WinError 6\]"):
        list(directory_enumeration.enumerate_names(0))


def test_empty_directory_is_empty_and_can_be_restarted(tmp_path: Path) -> None:
    kernel = windows_ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
    ]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_int
    handle = kernel.CreateFileW(str(tmp_path), 1, 7, None, 3, 0x02000000, None)
    assert handle != ctypes.c_void_p(-1).value
    try:
        assert list(directory_enumeration.enumerate_names(handle)) == []
        assert list(directory_enumeration.enumerate_names(handle)) == []
    finally:
        assert kernel.CloseHandle(handle)


def test_nonterminal_enumeration_error_is_not_silently_ignored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    native: Any = directory_enumeration

    def fail(*args: object) -> int:
        windows_ctypes.set_last_error(5)
        return 0

    monkeypatch.setattr(native._kernel32, "GetFileInformationByHandleEx", fail)
    with pytest.raises(PermissionError):
        list(directory_enumeration.enumerate_names(123))


def test_error_after_a_batch_is_propagated(monkeypatch: pytest.MonkeyPatch) -> None:
    native: Any = directory_enumeration
    calls = 0

    def batch_then_error(handle: int, kind: int, buffer: Any, size: int) -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            data = bytearray(112)
            data[60:64] = (2).to_bytes(4, "little")
            data[104:106] = "x".encode("utf-16-le")
            ctypes.memmove(buffer, bytes(data), len(data))
            return 1
        windows_ctypes.set_last_error(5)
        return 0

    monkeypatch.setattr(native._kernel32, "GetFileInformationByHandleEx", batch_then_error)
    entries = directory_enumeration.enumerate_names(123)
    assert next(entries) == "x"
    with pytest.raises(PermissionError):
        next(entries)


def test_unsupported_platform_refuses_access(monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as scoped:
        scoped.setattr(sys, "platform", "unsupported-test-platform")
        module: Any = runpy.run_path(str(Path(directory_enumeration.__file__)))
    with pytest.raises(OSError, match="not supported"):
        module["enumerate_names"](0)
