"""Synthetic characterizations of Windows no-follow file opens and stream lifetime."""

import os
import sys
from pathlib import Path
from typing import Any

import pytest

from backend.infrastructure.storage import local_handle
from backend.infrastructure.storage.local_handle import UnsafeLocalFileError

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows handle boundary")


def _skip_if_symlink_unavailable(error: OSError) -> None:
    if getattr(error, "winerror", None) in (1, 5, 50, 1314):
        pytest.skip(f"Creating a file symlink is unavailable: {error}")
    raise error


@pytest.mark.parametrize("code", [1, 5, 50, 1314])
def test_symlink_capability_errors_skip(code: int) -> None:
    with pytest.raises(pytest.skip.Exception):
        _skip_if_symlink_unavailable(OSError(0, "fixture", None, code))


def test_unexpected_symlink_error_fails() -> None:
    error = OSError(0, "fixture", None, 3)
    with pytest.raises(OSError, match="fixture") as caught:
        _skip_if_symlink_unavailable(error)
    assert caught.value is error


def test_leaf_replaced_with_symlink_before_open_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    leaf = folder / "leaf.bin"
    leaf.write_bytes(b"original fixture")
    target = tmp_path / "target.bin"
    target.write_bytes(b"target fixture")
    link = folder / "link.bin"
    try:
        link.symlink_to(target)
    except OSError as error:
        _skip_if_symlink_unavailable(error)
    platform: Any = local_handle
    original_open = platform._open
    replaced = False

    def substitute(parent: int | None, name: str, *, exclusive_write: bool) -> int:
        nonlocal replaced
        if name == leaf.name and exclusive_write:
            os.rename(leaf, folder / "original.bin")
            os.rename(link, leaf)
            replaced = True
        return int(original_open(parent, name, exclusive_write=exclusive_write))

    monkeypatch.setattr(local_handle, "_open", substitute)
    with pytest.raises(UnsafeLocalFileError):
        with local_handle.open_local_file(leaf):
            pytest.fail("a substituted symlink must not yield a stream")
    assert replaced
    assert target.read_bytes() == b"target fixture"
    assert (folder / "original.bin").read_bytes() == b"original fixture"
    os.rename(folder, tmp_path / "released")


def test_plain_leaf_replacement_before_open_reads_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    leaf = folder / "leaf.bin"
    leaf.write_bytes(b"original fixture")
    replacement = folder / "replacement.bin"
    replacement.write_bytes(b"replacement fixture")
    platform: Any = local_handle
    original_open = platform._open
    replaced = False

    def substitute(parent: int | None, name: str, *, exclusive_write: bool) -> int:
        nonlocal replaced
        if name == leaf.name and exclusive_write:
            os.rename(leaf, folder / "original.bin")
            os.rename(replacement, leaf)
            replaced = True
        return int(original_open(parent, name, exclusive_write=exclusive_write))

    monkeypatch.setattr(local_handle, "_open", substitute)
    with local_handle.open_local_file(leaf) as (stream, _):
        assert stream.read() == b"replacement fixture"
    assert replaced
    assert (folder / "original.bin").read_bytes() == b"original fixture"
    os.rename(folder, tmp_path / "released")


def test_retained_stream_across_write_and_rename_attempts(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    leaf = folder / "leaf.bin"
    content = b"first" + b"middle fixture" * 2048 + b"last"
    leaf.write_bytes(content)
    with local_handle.open_local_file(leaf) as (stream, _):
        assert stream.read(5) == b"first"
        with pytest.raises(PermissionError):
            with leaf.open("r+b") as writer:
                writer.write(b"replacement")
        with pytest.raises(PermissionError):
            os.rename(leaf, folder / "moved.bin")
        assert stream.read() == content[5:]
    assert leaf.read_bytes() == content
    os.rename(folder, tmp_path / "released")
