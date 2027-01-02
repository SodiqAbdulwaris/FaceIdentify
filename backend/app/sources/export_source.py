"""Copy an original out of the library, into a folder the person picked (API section 5.1).

The copy is the original's exact bytes, checked against the hash recorded when it was imported. A
file already in the folder is never replaced: the copy is written under a name of its own and then
renamed, which on Windows fails when the name is taken. The next free name is used ("a (2).jpg").
A file that already holds these bytes under one of those names is left as it is, so exporting again
adds only what is new.
"""

import hashlib
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from backend.infrastructure.storage.files import digest_path

_CHUNK = 1024 * 1024
_LONGEST_STEM = 150
_NOT_IN_A_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_DEVICE = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)\s*(\.|$)", re.IGNORECASE)


class OriginalChangedError(Exception):
    """The original is not there, cannot be read, or is not what was imported."""


@dataclass(frozen=True, slots=True)
class Exported:
    name: str
    already_there: bool


def file_name(name: str) -> str:
    """`name` as Windows accepts it: an original may have been imported under any name."""
    path = Path(_NOT_IN_A_NAME.sub("_", name).strip(" ."))
    stem = path.stem[:_LONGEST_STEM].rstrip(" .") or "photo"
    return ("_" if _DEVICE.match(stem) else "") + stem + path.suffix


def export_copy(
    original: Path, sha256: bytes | None, folder: Path, name: str, *, copy_id: uuid.UUID
) -> Exported:
    """Put a copy of `original` in `folder` as `name`, or the next free one. Raises
    `OriginalChangedError`, or `OSError` when the folder does not take it; either way nothing is
    left in the folder. `sha256` is what was recorded for the original, if anything was."""
    try:
        sha256 = sha256 or digest_path(original).sha256
        stream = original.open("rb")
    except OSError as error:
        raise OriginalChangedError(type(error).__name__) from error
    with stream:
        size = os.fstat(stream.fileno()).st_size
        number = 1
        while os.path.lexists(taken := folder / _numbered(name, number)):
            if _holds(taken, size, sha256):
                return Exported(taken.name, already_there=True)
            number += 1
        part = folder / f".faceidentify-{copy_id.hex}.part"
        copy = part.open("xb")  # (from here on the file is ours to remove)
        try:
            with copy:  # (closing writes what is left, so a full disk can fail there too)
                digest = hashlib.sha256()
                while chunk := _read(stream):
                    digest.update(chunk)
                    copy.write(chunk)
                copy.flush()
                os.fsync(copy.fileno())
            if digest.digest() != sha256:
                raise OriginalChangedError("its bytes have changed")
            while True:
                try:
                    os.rename(part, taken)  # (never replaces a file on Windows)
                    return Exported(taken.name, already_there=False)
                except FileExistsError:  # taken meanwhile
                    number += 1
                    taken = folder / _numbered(name, number)
        finally:
            part.unlink(missing_ok=True)


def is_within(folder: Path, root: Path) -> bool:
    """Whether `folder` is `root` or in it, however its path is spelled (`\\\\?\\C:\\…`, a share of
    this computer): the folders themselves are compared, not their names."""
    folder = folder.resolve()
    return any(_same(parent, root) for parent in (folder, *folder.parents))


def _same(folder: Path, root: Path) -> bool:
    try:
        return folder.samefile(root)
    except OSError:  # one that cannot be looked at, such as the top of a share
        return False


def _holds(taken: Path, size: int, sha256: bytes) -> bool:
    try:
        return (
            taken.is_file() and taken.stat().st_size == size and digest_path(taken).sha256 == sha256
        )
    except OSError:  # locked, or not ours to read: it is somebody's file, so take the next name
        return False


def _read(stream: BinaryIO) -> bytes:
    try:
        return stream.read(_CHUNK)
    except OSError as error:  # (its drive was taken out, not the folder's)
        raise OriginalChangedError(type(error).__name__) from error


def _numbered(name: str, number: int) -> str:
    path = Path(name)
    return name if number == 1 else f"{path.stem} ({number}){path.suffix}"
