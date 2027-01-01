"""Copying an original out of the library: never over a file, and nothing left after a failure."""

import hashlib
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
