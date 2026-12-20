"""Characterize synthetic metadata changes while a local parent handle is held."""

import ctypes
import sys
from pathlib import Path
from typing import Any

import pytest

from backend.infrastructure.storage import local_handle

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows handle boundary")


def test_parent_attributes_can_change_after_inspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "fixture-parent"
    folder.mkdir()
    (folder / "fixture-file").write_bytes(b"synthetic")
    platform: Any = local_handle
    windows: Any = ctypes
    kernel = windows.WinDLL("kernel32", use_last_error=True)
    kernel.GetFileAttributesW.argtypes = [ctypes.c_wchar_p]
    kernel.GetFileAttributesW.restype = ctypes.c_uint32
    kernel.SetFileAttributesW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
    kernel.SetFileAttributesW.restype = ctypes.c_int
    original_attributes = kernel.GetFileAttributesW(str(folder))
    assert original_attributes != 0xFFFFFFFF
    assert not original_attributes & 0x2
    original_open = platform._open
    original_plain = platform._plain
    inspected: set[int] = set()
    changed = False

    def inspect(handle: int, *, directory: bool) -> None:
        original_plain(handle, directory=directory)
        if directory:
            inspected.add(handle)

    def change_before_child(parent: int | None, name: str, *, exclusive_write: bool) -> int:
        nonlocal changed
        if name == "fixture-file":
            assert parent is not None
            assert parent in inspected
            assert kernel.SetFileAttributesW(str(folder), original_attributes | 0x2)
            assert kernel.GetFileAttributesW(str(folder)) & 0x2
            attributes = platform._AttributeTag()
            assert platform._kernel32.GetFileInformationByHandleEx(
                parent, 9, ctypes.byref(attributes), ctypes.sizeof(attributes)
            )
            assert attributes.FileAttributes & 0x2
            changed = True
        return int(original_open(parent, name, exclusive_write=exclusive_write))

    monkeypatch.setattr(platform, "_plain", inspect)
    monkeypatch.setattr(platform, "_open", change_before_child)
    try:
        with local_handle.open_local_file(folder / "fixture-file") as (stream, _):
            assert stream.read() == b"synthetic"
        assert changed
    finally:
        assert kernel.SetFileAttributesW(str(folder), original_attributes)
