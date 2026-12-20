"""Local no-follow handle reads: no real network targets or user files."""

import ctypes
import os
import runpy
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from backend.infrastructure.storage import local_handle
from backend.infrastructure.storage.local_handle import UnsafeLocalFileError

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows handle boundary")


def test_unsupported_platform_refuses_access(monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as scoped:
        scoped.setattr(sys, "platform", "unsupported-test-platform")
        module = runpy.run_path(str(Path(local_handle.__file__)))
    with pytest.raises(ValueError, match="not supported"):
        module["open_local_file"](Path("fixture"))
    with pytest.raises(ValueError, match="not supported"):
        module["ensure_absent"](0, ())
    with pytest.raises(ValueError, match="not supported"):
        module["open_local_directory"](Path("fixture"))
    with pytest.raises(ValueError, match="not supported"):
        module["open_child_directory"](0, "fixture")


def test_native_reader_refuses_unreadable_attributes_and_non_disk_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    platform: Any = local_handle
    with monkeypatch.context() as scoped:
        scoped.setattr(platform._kernel32, "GetFileInformationByHandleEx", lambda *_: 0)
        with pytest.raises(UnsafeLocalFileError, match="Cannot examine"):
            platform._plain(0, directory=False)
    with monkeypatch.context() as scoped:
        scoped.setattr(platform._kernel32, "GetFileInformationByHandleEx", lambda *_: 1)
        scoped.setattr(platform._kernel32, "GetFileType", lambda *_: 2)
        with pytest.raises(UnsafeLocalFileError, match="disk files"):
            platform._plain(0, directory=False)


def test_oversized_component_and_parent_traversal_are_rejected() -> None:
    platform: Any = local_handle
    with pytest.raises(UnsafeLocalFileError, match="too long"):
        platform._open(None, "a" * 32767, exclusive_write=False)
    with pytest.raises(UnsafeLocalFileError):
        with local_handle.open_local_file(Path(r"C:\fixture\..\other")):
            pass


def test_plain_file_is_read_and_database_sidecars_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    path.write_bytes(b"fixture")
    with local_handle.open_local_file(path) as (stream, parent):
        assert stream.read() == b"fixture"
        local_handle.ensure_absent(parent, ("library.db-wal", "library.db-shm"))
        (tmp_path / "library.db-wal").write_bytes(b"fixture")
        with pytest.raises(UnsafeLocalFileError, match="sidecar"):
            local_handle.ensure_absent(parent, ("library.db-wal",))


@pytest.mark.parametrize("mapping", [r"\Device\Mup\server\share", r"\??\C:\hidden"])
def test_unc_and_nonlocal_drives_are_rejected_before_open(
    monkeypatch: pytest.MonkeyPatch, mapping: str
) -> None:
    def forbidden(*args: object, **kwargs: object) -> int:
        raise AssertionError("no file or network open is permitted")

    monkeypatch.setattr(local_handle, "_open", forbidden)
    with pytest.raises(UnsafeLocalFileError):
        with local_handle.open_local_file(Path(r"\\\\example.invalid\share\file")):
            pass
    monkeypatch.setattr(local_handle, "_query_dos_device", lambda _: mapping)
    with pytest.raises(UnsafeLocalFileError):
        with local_handle.open_local_file(Path(r"Z:\file")):
            pass


def test_existing_sqlite_writer_blocks_snapshot_and_snapshot_blocks_writer(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    with closing(sqlite3.connect(database)) as writer:
        writer.execute("CREATE TABLE demo (value TEXT)")
        writer.commit()
        with pytest.raises(PermissionError):
            with local_handle.open_local_file(database):
                pass

    def write_database() -> None:
        with closing(sqlite3.connect(database)) as writer:
            writer.execute("INSERT INTO demo VALUES ('fixture')")
            writer.commit()

    with local_handle.open_local_file(database):
        with pytest.raises(sqlite3.OperationalError):
            write_database()


def test_unicode_components_and_exclusive_read(tmp_path: Path) -> None:
    folder = tmp_path / "fixture-😀"
    folder.mkdir()
    path = folder / "model.bin"
    path.write_bytes(b"fixture")
    with local_handle.open_local_file(path) as (stream, _):
        assert stream.read() == b"fixture"
        with pytest.raises(PermissionError):
            os.rename(path, folder / "renamed.bin")
        with pytest.raises(PermissionError):
            os.rename(folder, tmp_path / "replaced")


def test_caller_exception_releases_handles(tmp_path: Path) -> None:
    folder = tmp_path / "fixture"
    folder.mkdir()
    path = folder / "file"
    path.write_bytes(b"fixture")
    with pytest.raises(RuntimeError, match="fixture failure"):
        with local_handle.open_local_file(path):
            raise RuntimeError("fixture failure")
    os.rename(folder, tmp_path / "renamed")


def test_validation_failure_releases_open_handles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "fixture"
    folder.mkdir()
    path = folder / "file"
    path.write_bytes(b"fixture")
    platform: Any = local_handle
    original = platform._plain

    def reject_file(handle: int, *, directory: bool) -> None:
        if not directory:
            raise UnsafeLocalFileError("fixture failure")
        original(handle, directory=directory)

    monkeypatch.setattr(platform, "_plain", reject_file)
    with pytest.raises(UnsafeLocalFileError, match="fixture failure"):
        with local_handle.open_local_file(path):
            pass
    os.rename(folder, tmp_path / "renamed")


@pytest.mark.parametrize("conversion", ["open_osfhandle", "fdopen"])
def test_stream_conversion_failure_releases_handles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, conversion: str
) -> None:
    folder = tmp_path / "fixture"
    folder.mkdir()
    path = folder / "file"
    path.write_bytes(b"fixture")
    platform: Any = local_handle

    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("fixture failure")

    target = platform.msvcrt if conversion == "open_osfhandle" else platform.os
    with monkeypatch.context() as scoped:
        scoped.setattr(target, conversion, fail)
        with pytest.raises(OSError, match="fixture failure"):
            with local_handle.open_local_file(path):
                pass
    os.rename(folder, tmp_path / "renamed")


def test_real_directory_symlink_is_not_followed(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    (target / "file").write_bytes(b"fixture")
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Creating a directory symlink is unavailable: {error}")
    with pytest.raises(UnsafeLocalFileError):
        with local_handle.open_local_file(link / "file"):
            pass


def test_parent_cannot_be_replaced_during_walk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "fixture"
    folder.mkdir()
    (folder / "file").write_bytes(b"fixture")
    platform: Any = local_handle
    original = platform._open
    attempted = False

    def attempt_replace(parent: int | None, name: str, *, exclusive_write: bool) -> int:
        nonlocal attempted
        if name == "file":
            attempted = True
            with pytest.raises(PermissionError):
                os.rename(folder, tmp_path / "moved")
        return int(original(parent, name, exclusive_write=exclusive_write))

    monkeypatch.setattr(platform, "_open", attempt_replace)
    with local_handle.open_local_file(folder / "file") as (stream, _):
        assert stream.read() == b"fixture"
    assert attempted


def test_every_component_uses_native_no_follow_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "file"
    path.write_bytes(b"fixture")
    platform: Any = local_handle
    original = platform._ntdll.NtCreateFile
    options: list[int] = []

    def observe(*args: Any) -> int:
        options.append(args[8])
        return int(original(*args))

    monkeypatch.setattr(platform._ntdll, "NtCreateFile", observe)
    with local_handle.open_local_file(path) as (stream, _):
        assert stream.read() == b"fixture"
    assert len(options) > 1
    assert all(option & 0x200000 for option in options)
    assert all(option & 0x400000 for option in options)


@pytest.mark.parametrize(
    "name", ["", ".", "..", r"folder\file", "folder/file", "file:stream", "NUL"]
)
def test_sidecar_names_cannot_traverse_or_open_devices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    path = tmp_path / "library.db"
    path.write_bytes(b"fixture")
    with local_handle.open_local_file(path) as (_, parent):

        def forbidden(*args: object, **kwargs: object) -> int:
            raise AssertionError("unsafe names must not be opened")

        monkeypatch.setattr(local_handle, "_open", forbidden)
        with pytest.raises(UnsafeLocalFileError):
            local_handle.ensure_absent(parent, (name,))


def test_reparse_component_is_refused_before_the_next_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "link-like"
    folder.mkdir()
    (folder / "file").write_bytes(b"fixture")
    platform: Any = local_handle
    real_open = platform._open
    real_plain = platform._plain
    opened: list[str] = []
    flagged: set[int] = set()

    def open_component(parent: int | None, name: str, *, exclusive_write: bool) -> int:
        opened.append(name)
        handle: int = real_open(parent, name, exclusive_write=exclusive_write)
        if name == "link-like":
            flagged.add(handle)
        return handle

    def plain(handle: int, *, directory: bool) -> None:
        if handle in flagged:
            original = platform._kernel32.GetFileInformationByHandleEx

            def reparse(_handle: int, _kind: int, info: Any, _size: int) -> int:
                pointer: Any = ctypes.cast(info, ctypes.POINTER(platform._AttributeTag))
                tag = pointer.contents
                tag.FileAttributes = 0x400
                return 1

            monkeypatch.setattr(platform._kernel32, "GetFileInformationByHandleEx", reparse)
            try:
                real_plain(handle, directory=directory)
            finally:
                monkeypatch.setattr(platform._kernel32, "GetFileInformationByHandleEx", original)
        else:
            real_plain(handle, directory=directory)

    monkeypatch.setattr(local_handle, "_open", open_component)
    monkeypatch.setattr(local_handle, "_plain", plain)
    with pytest.raises(UnsafeLocalFileError, match="Links"):
        with local_handle.open_local_file(folder / "file"):
            pass
    assert opened[-1] == "link-like"
    assert "file" not in opened
