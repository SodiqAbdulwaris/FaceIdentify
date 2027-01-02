"""Copying an original out of the library: never over a file, and nothing left after a failure."""

import hashlib
import io
import os
import uuid
from pathlib import Path
from typing import Any

import pytest

from backend.app.sources.export_source import (
    Exported,
    OriginalChangedError,
    export_copy,
    file_name,
    is_within,
)

COPY = uuid.UUID(int=7)
DATA = b"a photograph"
DIGEST = hashlib.sha256(DATA).digest()


@pytest.fixture
def original(tmp_path: Path) -> Path:
    path = tmp_path / "library" / "0a1b"
    path.parent.mkdir()
    path.write_bytes(DATA)
    return path


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "out"
    path.mkdir()
    return path


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("IMG_1.jpg", "IMG_1.jpg"),
        ('a<b>:"c/d\\e|f?g*.png', "a_b___c_d_e_f_g_.png"),
        (" trailing. ", "trailing"),
        ("con.jpg", "_con.jpg"),
        ("console.jpg", "console.jpg"),
        ("...", "photo"),
        ("x" * 400 + ".jpg", "x" * 150 + ".jpg"),
    ],
)
def test_a_name_is_made_one_that_windows_accepts(name: str, expected: str) -> None:
    assert file_name(name) == expected


def test_a_copy_has_the_same_bytes_and_a_second_export_adds_nothing(
    original: Path, folder: Path
) -> None:
    assert export_copy(original, DIGEST, folder, "a.jpg", copy_id=COPY) == Exported("a.jpg", False)
    assert export_copy(original, None, folder, "a.jpg", copy_id=COPY) == Exported("a.jpg", True)

    assert names(folder) == ["a.jpg"]
    assert (folder / "a.jpg").read_bytes() == DATA


def test_a_file_in_the_folder_is_never_replaced(original: Path, folder: Path) -> None:
    (folder / "A.JPG").write_bytes(b"x" * len(DATA))  # (the same size, and the same name here)
    (folder / "a (2).jpg").mkdir()

    copied = export_copy(original, DIGEST, folder, "a.jpg", copy_id=COPY)

    assert copied == Exported("a (3).jpg", False)
    assert (folder / "A.JPG").read_bytes() == b"x" * len(DATA)
    assert names(folder) == ["A.JPG", "a (2).jpg", "a (3).jpg"]


def test_a_name_that_is_taken_while_copying_is_not_replaced_either(
    original: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rename = os.rename

    def taken_meanwhile(source: Any, target: Any) -> None:
        if Path(target).name == "a.jpg":
            Path(target).write_bytes(b"theirs")
        rename(source, target)

    monkeypatch.setattr(os, "rename", taken_meanwhile)

    copied = export_copy(original, DIGEST, folder, "a.jpg", copy_id=COPY)

    assert copied == Exported("a (2).jpg", False)
    assert (folder / "a.jpg").read_bytes() == b"theirs"
    assert names(folder) == ["a (2).jpg", "a.jpg"]


def test_an_original_that_changed_or_is_gone_leaves_nothing(original: Path, folder: Path) -> None:
    original.write_bytes(b"something else")
    with pytest.raises(OriginalChangedError):
        export_copy(original, DIGEST, folder, "a.jpg", copy_id=COPY)
    original.unlink()
    with pytest.raises(OriginalChangedError):
        export_copy(original, DIGEST, folder, "a.jpg", copy_id=COPY)

    assert names(folder) == []


def test_a_disk_that_fills_up_leaves_nothing(
    original: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(descriptor: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)

    with pytest.raises(OSError, match="No space"):
        export_copy(original, DIGEST, folder, "a.jpg", copy_id=COPY)

    assert names(folder) == []


class _Full(io.FileIO):
    def write(self, _: Any) -> int:
        raise OSError(28, "No space left on device")


class _Unplugged(io.FileIO):
    def readinto(self, _: Any) -> int:
        raise OSError(21, "The device is not ready")

    readall = None  # type: ignore[assignment]


def _open_as(monkeypatch: pytest.MonkeyPatch, which: str, raw: type[io.FileIO]) -> None:
    usual = Path.open

    def opened(path: Path, mode: str = "r", *rest: Any, **named: Any) -> Any:
        if path.name.endswith(which):
            wrapper = io.BufferedWriter if "x" in mode else io.BufferedReader
            return wrapper(raw(path, mode.replace("b", "")))
        return usual(path, mode, *rest, **named)

    monkeypatch.setattr(Path, "open", opened)


def test_a_disk_that_fills_up_on_the_last_bytes_leaves_nothing(
    original: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _open_as(monkeypatch, ".part", _Full)  # (a small file is written only when it is flushed)

    with pytest.raises(OSError, match="No space"):
        export_copy(original, DIGEST, folder, "a.jpg", copy_id=COPY)

    assert names(folder) == []


def test_an_original_whose_drive_goes_is_not_blamed_on_the_folder(
    original: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _open_as(monkeypatch, original.name, _Unplugged)

    with pytest.raises(OriginalChangedError):
        export_copy(original, DIGEST, folder, "a.jpg", copy_id=COPY)

    assert names(folder) == []


def test_a_file_that_cannot_be_read_takes_its_name_and_nothing_else(
    original: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (folder / "a.jpg").write_bytes(DATA)

    def locked(path: Path) -> Any:
        raise PermissionError(path)

    monkeypatch.setattr("backend.app.sources.export_source.digest_path", locked)

    assert export_copy(original, DIGEST, folder, "a.jpg", copy_id=COPY).name == "a (2).jpg"


def test_a_folder_in_the_library_is_known_however_it_is_spelled(tmp_path: Path) -> None:
    inside = tmp_path / "Library" / "in"
    inside.mkdir(parents=True)
    library = tmp_path / "Library"

    assert is_within(library, library)
    assert is_within(tmp_path / "LIBRARY" / "in" / ".." / "in", library)
    assert is_within(Path(f"\\\\?\\{inside}"), library)
    assert not is_within(tmp_path, library)
    assert not is_within(inside, tmp_path / "not there")
