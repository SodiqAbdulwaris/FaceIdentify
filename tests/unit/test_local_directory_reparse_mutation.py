"""Characterize a junction mutation on an inspected synthetic directory handle."""

import ctypes
import os
import struct
import sys
from pathlib import Path
from typing import Any

import pytest

from backend.infrastructure.storage import local_handle
from backend.infrastructure.storage.local_handle import UnsafeLocalFileError
from backend.infrastructure.storage.local_path import DosDevice, classify_dos_device

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows handle boundary")


def test_retained_directory_can_gain_junction_reparse_point(tmp_path: Path) -> None:
    source = tmp_path / "empty-source"
    target = tmp_path / "local-target"
    source.mkdir()
    target.mkdir()
    (target / "fixture").write_bytes(b"synthetic")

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
    kernel.DeviceIoControl.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_void_p,
    ]
    kernel.DeviceIoControl.restype = ctypes.c_int
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_int

    platform: Any = local_handle
    kind, device = classify_dos_device(platform._query_dos_device(source.drive))
    assert kind is DosDevice.LOCAL
    held: list[int] = []
    writer: int | None = None
    try:
        parent = platform._open(None, device + "\\", exclusive_write=False)
        held.append(parent)
        platform._plain(parent, directory=True)
        for part in source.parts[1:]:
            parent = platform._open(parent, part, exclusive_write=False)
            held.append(parent)
            platform._plain(parent, directory=True)

        writer = kernel.CreateFileW(str(source), 0x100, 0x3, None, 3, 0x02200000, None)
        assert writer is not None
        assert writer != ctypes.c_void_p(-1).value
        substitute = ("\\??\\" + str(target)).encode("utf-16-le")
        printable = str(target).encode("utf-16-le")
        names = substitute + b"\0\0" + printable + b"\0\0"
        data = (
            struct.pack(
                "<IHHHHHH",
                0xA0000003,
                8 + len(names),
                0,
                0,
                len(substitute),
                len(substitute) + 2,
                len(printable),
            )
            + names
        )
        buffer = ctypes.create_string_buffer(data)
        returned = ctypes.c_uint32()
        assert kernel.DeviceIoControl(
            writer, 0x900A4, buffer, len(data), None, 0, ctypes.byref(returned), None
        )

        with pytest.raises(UnsafeLocalFileError, match="Links"):
            platform._plain(parent, directory=True)

        def open_child() -> None:
            child = platform._open(parent, "fixture", exclusive_write=False)
            platform._close(child)

        with pytest.raises(OSError, match=r"\[WinError 1921\]") as failure:
            open_child()
        assert getattr(failure.value, "winerror", None) == 1921
        assert (target / "fixture").read_bytes() == b"synthetic"
    finally:
        if writer and writer != ctypes.c_void_p(-1).value:
            kernel.CloseHandle(writer)
        for handle in reversed(held):
            platform._close(handle)
        os.rmdir(source)
