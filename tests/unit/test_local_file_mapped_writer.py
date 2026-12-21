"""Synthetic Windows characterization of a preexisting writable mapped view."""

import ctypes
import sys
from pathlib import Path
from typing import Any

import pytest

from backend.infrastructure.storage.local_handle import open_local_file

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows handle boundary")


def test_writable_view_blocks_reader_after_mapping_handles_close(tmp_path: Path) -> None:
    path = tmp_path / "fixture.bin"
    path.write_bytes(b"A" * 65536)
    windows: Any = ctypes
    kernel = windows.WinDLL("kernel32", use_last_error=True)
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
    kernel.CreateFileMappingW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_wchar_p,
    ]
    kernel.CreateFileMappingW.restype = ctypes.c_void_p
    kernel.MapViewOfFile.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_size_t,
    ]
    kernel.MapViewOfFile.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_int
    kernel.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    kernel.UnmapViewOfFile.restype = ctypes.c_int

    file_handle = None
    mapping_handle = None
    view = None
    try:
        file_handle = kernel.CreateFileW(str(path), 0xC0000000, 3, None, 3, 0x80, None)
        if file_handle == ctypes.c_void_p(-1).value:
            file_handle = None
            raise windows.WinError(windows.get_last_error())
        mapping_handle = kernel.CreateFileMappingW(file_handle, None, 4, 0, 0, None)
        if not mapping_handle:
            raise windows.WinError(windows.get_last_error())
        view = kernel.MapViewOfFile(mapping_handle, 6, 0, 0, 0)
        if not view:
            raise windows.WinError(windows.get_last_error())

        assert kernel.CloseHandle(mapping_handle)
        mapping_handle = None
        assert kernel.CloseHandle(file_handle)
        file_handle = None

        with pytest.raises(PermissionError) as failure:
            with open_local_file(path):
                pytest.fail("a writable view should block this reader in this fixture")
        assert getattr(failure.value, "winerror", None) == 32
        ctypes.memmove(view + 32768, b"CHANGED!", 8)
        assert ctypes.string_at(view + 32768, 8) == b"CHANGED!"

        assert kernel.UnmapViewOfFile(view)
        view = None
        with open_local_file(path) as (stream, _):
            stream.seek(32768)
            assert stream.read(8) == b"CHANGED!"
    finally:
        if view:
            kernel.UnmapViewOfFile(view)
        if mapping_handle:
            kernel.CloseHandle(mapping_handle)
        if file_handle:
            kernel.CloseHandle(file_handle)
