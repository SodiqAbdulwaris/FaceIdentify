"""Synthetic Windows fixtures for the experimental directory handle contexts."""

import os
import sys
from pathlib import Path
from typing import Any

import pytest

from backend.infrastructure.storage import local_handle
from backend.infrastructure.storage.local_handle import UnsafeLocalFileError

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows handle boundary")


@pytest.mark.parametrize(
    "name", ["", ".", "..", "a/b", "a\\b", "a:stream", "NUL.txt", "name.", "name ", "a\x00b"]
)
def test_unsafe_child_refused_before_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    with local_handle.open_local_directory(tmp_path) as parent:

        def forbidden(*args: object, **kwargs: object) -> int:
            raise AssertionError("unsafe name was opened")

        monkeypatch.setattr(local_handle, "_open", forbidden)
        with pytest.raises(UnsafeLocalFileError):
            with local_handle.open_child_directory(parent, name):
                pass


@pytest.mark.parametrize("mapping", [r"\Device\Mup\server\share", r"\??\C:\hidden"])
def test_remote_and_alias_refused_before_open(
    monkeypatch: pytest.MonkeyPatch, mapping: str
) -> None:
    def forbidden(*args: object, **kwargs: object) -> int:
        raise AssertionError("nonlocal path was opened")

    monkeypatch.setattr(local_handle, "_open", forbidden)
    with pytest.raises(UnsafeLocalFileError):
        with local_handle.open_local_directory(Path(r"\\server\share")):
            pass
    monkeypatch.setattr(local_handle, "_query_dos_device", lambda _: mapping)
    with pytest.raises(UnsafeLocalFileError):
        with local_handle.open_local_directory(Path(r"Z:\fixture")):
            pass


def test_retained_parent_and_child_refuse_replacement_and_release(tmp_path: Path) -> None:
    parent_path = tmp_path / "parent"
    child_path = parent_path / "child"
    child_path.mkdir(parents=True)
    with local_handle.open_local_directory(parent_path) as parent:
        with pytest.raises(PermissionError):
            os.rename(parent_path, tmp_path / "moved")
        with local_handle.open_child_directory(parent, "child"):
            with pytest.raises(PermissionError):
                os.rename(child_path, parent_path / "moved")
    os.rename(parent_path, tmp_path / "moved")


def test_child_type_and_inspection_failure_release_handles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "file").write_bytes(b"fixture")
    child_path = tmp_path / "child"
    child_path.mkdir()
    with local_handle.open_local_directory(tmp_path) as parent:
        with pytest.raises(UnsafeLocalFileError):
            with local_handle.open_child_directory(parent, "file"):
                pass

        def reject(*args: object, **kwargs: object) -> None:
            raise UnsafeLocalFileError("inspection failed")

        with monkeypatch.context() as scoped:
            scoped.setattr(local_handle, "_plain", reject)
            with pytest.raises(UnsafeLocalFileError, match="inspection failed"):
                with local_handle.open_child_directory(parent, "child"):
                    pass
        os.rename(child_path, tmp_path / "renamed")


def test_reparse_child_is_refused_and_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    child = tmp_path / "child"
    child.mkdir()
    platform: Any = local_handle
    with local_handle.open_local_directory(tmp_path) as parent:

        def reparse(_handle: int, _kind: int, info: Any, _size: int) -> int:
            import ctypes

            tag = ctypes.cast(info, ctypes.POINTER(platform._AttributeTag)).contents
            tag.FileAttributes = 0x410
            return 1

        with monkeypatch.context() as scoped:
            scoped.setattr(platform._kernel32, "GetFileInformationByHandleEx", reparse)
            with pytest.raises(UnsafeLocalFileError, match="Links"):
                with local_handle.open_child_directory(parent, "child"):
                    pass
        os.rename(child, tmp_path / "renamed")


def test_caller_failure_closes_directory_handles(tmp_path: Path) -> None:
    parent = tmp_path / "parent"
    (parent / "child").mkdir(parents=True)
    with (
        pytest.raises(RuntimeError, match="fixture"),
        local_handle.open_local_directory(parent) as handle,
        local_handle.open_child_directory(handle, "child"),
    ):
        raise RuntimeError("fixture")
    os.rename(parent, tmp_path / "renamed")


def test_replaced_child_is_validated_at_open(tmp_path: Path) -> None:
    child = tmp_path / "child"
    child.mkdir()
    with local_handle.open_local_directory(tmp_path) as parent:
        os.rename(child, tmp_path / "old-child")
        child.write_bytes(b"replacement")
        with pytest.raises(UnsafeLocalFileError):
            with local_handle.open_child_directory(parent, "child"):
                pass


def test_real_symlink_child_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Creating a directory symlink is unavailable: {error}")
    with local_handle.open_local_directory(tmp_path) as parent:
        with pytest.raises(UnsafeLocalFileError):
            with local_handle.open_child_directory(parent, "link"):
                pass


def test_intermediate_inspection_failure_releases_handles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "intermediate"
    directory.mkdir()
    platform: Any = local_handle
    original = platform._plain
    opened = False
    real_open = platform._open

    def observe(parent: int | None, name: str, *, exclusive_write: bool) -> int:
        nonlocal opened
        handle: int = real_open(parent, name, exclusive_write=exclusive_write)
        if name == "intermediate":
            opened = True
        return handle

    def inspect(handle: int, *, directory: bool) -> None:
        if opened:
            raise UnsafeLocalFileError("fixture inspection failure")
        original(handle, directory=directory)

    monkeypatch.setattr(platform, "_open", observe)
    monkeypatch.setattr(platform, "_plain", inspect)
    with pytest.raises(UnsafeLocalFileError, match="fixture inspection failure"):
        with local_handle.open_local_directory(directory):
            pass
    assert opened
    os.rename(directory, tmp_path / "renamed")


def test_child_open_failure_does_not_retain_parent(tmp_path: Path) -> None:
    directory = tmp_path / "parent"
    directory.mkdir()
    with local_handle.open_local_directory(directory) as parent:
        with pytest.raises(FileNotFoundError):
            with local_handle.open_child_directory(parent, "missing"):
                pass
    os.rename(directory, tmp_path / "renamed")


def test_root_inspection_failure_closes_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    platform: Any = local_handle
    real_close = platform._close
    closed: list[int] = []

    def close(handle: int) -> None:
        closed.append(handle)
        real_close(handle)

    def reject(*args: object, **kwargs: object) -> None:
        raise UnsafeLocalFileError("root inspection failed")

    monkeypatch.setattr(platform, "_close", close)
    monkeypatch.setattr(platform, "_plain", reject)
    with pytest.raises(UnsafeLocalFileError, match="root inspection failed"):
        with local_handle.open_local_directory(tmp_path):
            pass
    assert len(closed) == 1
