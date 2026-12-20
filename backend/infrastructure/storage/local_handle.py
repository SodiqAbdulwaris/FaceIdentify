"""Read plain local Windows files through no-follow, handle-relative opens.

This experimental boundary rejects links, volume aliases and offline placeholders. Its behavior
under filesystem filters, component replacement and recall has not yet been fully validated.
"""

import os
import stat
import sys
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import BinaryIO

from backend.infrastructure.storage.local_path import (
    DosDevice,
    _local_text,
    _query_dos_device,
    classify_dos_device,
    is_device_component,
)


class UnsafeLocalFileError(ValueError):
    """A path cannot be proven to name a plain local file."""


def _directory_component(name: str) -> None:
    if (
        not name
        or name in (".", "..")
        or name[-1] in " ."
        or any(ord(char) < 32 or char in "\\/" for char in name)
        or is_device_component(name)
    ):
        raise UnsafeLocalFileError("A plain directory component is required.")


if sys.platform == "win32":
    import ctypes
    import msvcrt

    class _UnicodeString(ctypes.Structure):
        _fields_ = (
            ("Length", ctypes.c_ushort),
            ("MaximumLength", ctypes.c_ushort),
            ("Buffer", ctypes.c_wchar_p),
        )

    class _ObjectAttributes(ctypes.Structure):
        _fields_ = (
            ("Length", ctypes.c_ulong),
            ("RootDirectory", ctypes.c_void_p),
            ("ObjectName", ctypes.POINTER(_UnicodeString)),
            ("Attributes", ctypes.c_ulong),
            ("SecurityDescriptor", ctypes.c_void_p),
            ("SecurityQualityOfService", ctypes.c_void_p),
        )

    class _IoStatus(ctypes.Structure):
        _fields_ = (("Status", ctypes.c_void_p), ("Information", ctypes.c_void_p))

    class _AttributeTag(ctypes.Structure):
        _fields_ = (("FileAttributes", ctypes.c_uint32), ("ReparseTag", ctypes.c_uint32))

    _ntdll = ctypes.WinDLL("ntdll")
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll.NtCreateFile.argtypes = [
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_ulong,
        ctypes.POINTER(_ObjectAttributes),
        ctypes.POINTER(_IoStatus),
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_ulong,
    ]
    _ntdll.NtCreateFile.restype = ctypes.c_long
    _ntdll.RtlNtStatusToDosError.argtypes = [ctypes.c_long]
    _ntdll.RtlNtStatusToDosError.restype = ctypes.c_ulong
    _kernel32.GetFileInformationByHandleEx.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    ]
    _kernel32.GetFileInformationByHandleEx.restype = ctypes.c_int
    _kernel32.GetFileType.argtypes = [ctypes.c_void_p]
    _kernel32.GetFileType.restype = ctypes.c_uint32
    _kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    _kernel32.CloseHandle.restype = ctypes.c_int
    _GONE = tuple(ctypes.c_long(value).value for value in (0xC0000034, 0xC000003A))
    _UNSAFE = (
        getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        | getattr(stat, "FILE_ATTRIBUTE_OFFLINE", 0x1000)
        | getattr(stat, "FILE_ATTRIBUTE_RECALL_ON_OPEN", 0x40000)
        | getattr(stat, "FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS", 0x400000)
    )
    _DIRECTORY = getattr(stat, "FILE_ATTRIBUTE_DIRECTORY", 0x10)

    def _open(parent: int | None, name: str, *, exclusive_write: bool) -> int:
        length = len(name.encode("utf-16-le"))
        if length > 65532:
            raise UnsafeLocalFileError("A path component is too long.")
        text = _UnicodeString(length, length + 2, name)
        attributes = _ObjectAttributes(
            ctypes.sizeof(_ObjectAttributes), parent, ctypes.pointer(text), 0x40, None, None
        )
        handle = ctypes.c_void_p()
        status_block = _IoStatus()
        status = _ntdll.NtCreateFile(
            ctypes.byref(handle),
            0x1 | 0x80 | 0x100000,
            ctypes.byref(attributes),
            ctypes.byref(status_block),
            None,
            0,
            0x1 if exclusive_write else 0x3,
            1,
            0x400000 | 0x200000 | 0x20,
            None,
            0,
        )
        if status in _GONE:
            raise FileNotFoundError(2, "Not found")
        if status < 0:
            raise ctypes.WinError(_ntdll.RtlNtStatusToDosError(status))
        return int(handle.value or 0)

    def _close(handle: int) -> None:
        _kernel32.CloseHandle(handle)

    def _plain(handle: int, *, directory: bool) -> None:
        info = _AttributeTag()
        if not _kernel32.GetFileInformationByHandleEx(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise UnsafeLocalFileError("Cannot examine a path component.")
        if info.FileAttributes & _UNSAFE or bool(info.FileAttributes & _DIRECTORY) != directory:
            raise UnsafeLocalFileError(
                "Links, offline files and unexpected file types are refused."
            )
        if _kernel32.GetFileType(handle) != 1:
            raise UnsafeLocalFileError("Only disk files are supported.")

    @contextmanager
    def open_local_directory(path: Path) -> Iterator[int]:
        """Retain an experimental no-follow directory walk until the context exits.

        This does not validate filesystem filters, recall or enumeration completeness.
        Child contexts must finish before their parent context exits.
        """
        if (
            _local_text(os.fspath(path)) is None
            or not path.is_absolute()
            or path.anchor.startswith("\\\\")
        ):
            raise UnsafeLocalFileError("An absolute local path is required.")
        for part in path.parts[1:]:
            _directory_component(part)
        kind, device = classify_dos_device(_query_dos_device(path.drive))
        if kind is not DosDevice.LOCAL:
            raise UnsafeLocalFileError("A direct local volume is required.")
        held: list[int] = []
        try:
            parent = _open(None, device + "\\", exclusive_write=False)
            held.append(parent)
            _plain(parent, directory=True)
            for part in path.parts[1:]:
                parent = _open(parent, part, exclusive_write=False)
                held.append(parent)
                _plain(parent, directory=True)
            yield parent
        finally:
            for handle in reversed(held):
                _close(handle)

    @contextmanager
    def open_child_directory(parent: int, name: str) -> Iterator[int]:
        """Open one untrusted name relative to a live verified retained directory handle.

        The caller must keep the parent context open until this context exits. An arbitrary
        integer handle does not establish locality or the caller's ownership of the parent.
        """
        _directory_component(name)
        child = _open(parent, name, exclusive_write=False)
        try:
            _plain(child, directory=True)
            yield child
        finally:
            _close(child)

    @contextmanager
    def open_local_file(path: Path) -> Iterator[tuple[BinaryIO, int]]:
        """Open a plain file and retain its parent handle; reject all links and nonlocal volumes."""
        text = _local_text(os.fspath(path))
        if text is None or not path.is_absolute() or path.anchor.startswith("\\\\"):
            raise UnsafeLocalFileError("An absolute local path is required.")
        if any(part in (".", "..") or is_device_component(part) for part in path.parts[1:]):
            raise UnsafeLocalFileError("Unsafe path component.")
        kind, device = classify_dos_device(_query_dos_device(path.drive))
        if kind is not DosDevice.LOCAL or not path.parts[1:]:
            raise UnsafeLocalFileError("A direct local volume is required.")
        held: list[int] = []
        try:
            parent = _open(None, device + "\\", exclusive_write=False)
            held.append(parent)
            _plain(parent, directory=True)
            for index, part in enumerate(path.parts[1:]):
                last = index == len(path.parts) - 2
                child = _open(parent, part, exclusive_write=last)
                held.append(child)
                _plain(child, directory=not last)
                if not last:
                    parent = child
            descriptor = msvcrt.open_osfhandle(held[-1], os.O_RDONLY | os.O_BINARY)
            held.pop()  # ownership passed to the descriptor
            try:
                stream = os.fdopen(descriptor, "rb")
            except BaseException:
                os.close(descriptor)
                raise
            with stream:
                yield stream, parent
        finally:
            for handle in reversed(held):
                _close(handle)

    def ensure_absent(parent: int, names: tuple[str, ...]) -> None:
        """Refuse any existing named sidecar without following it."""
        for name in names:
            if (
                not name
                or name in (".", "..")
                or "\\" in name
                or "/" in name
                or ":" in name
                or is_device_component(name)
            ):
                raise UnsafeLocalFileError("A plain sidecar name is required.")
            try:
                handle = _open(parent, name, exclusive_write=False)
            except FileNotFoundError:
                continue
            _close(handle)
            raise UnsafeLocalFileError("The database has a WAL, shared-memory or journal sidecar.")

else:

    def open_local_directory(path: Path) -> AbstractContextManager[int]:
        raise UnsafeLocalFileError("Local-only directory access is not supported on this platform.")

    def open_child_directory(parent: int, name: str) -> AbstractContextManager[int]:
        raise UnsafeLocalFileError("Local-only directory access is not supported on this platform.")

    def open_local_file(path: Path) -> AbstractContextManager[tuple[BinaryIO, int]]:
        raise UnsafeLocalFileError("Local-only file access is not supported on this platform.")

    def ensure_absent(parent: int, names: tuple[str, ...]) -> None:
        raise UnsafeLocalFileError("Local-only file access is not supported on this platform.")
