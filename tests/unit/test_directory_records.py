"""Directory entries are untrusted input, even when returned through a handle."""

import struct

import pytest

from backend.infrastructure.storage.directory_records import (
    InvalidDirectoryRecords,
    directory_names,
)


def record(name: str, *, more: bool = False) -> bytes:
    encoded = name.encode("utf-16-le")
    size = (104 + len(encoded) + 7) & ~7
    value = bytearray(size)
    struct.pack_into("<I", value, 0, size if more else 0)
    struct.pack_into("<I", value, 60, len(encoded))
    value[104 : 104 + len(encoded)] = encoded
    return bytes(value)


def test_reads_multiple_names_without_traversal_entries() -> None:
    data = record(".", more=True) + record("..", more=True) + record("face-😀.jpg")
    assert directory_names(data) == ["face-😀.jpg"]


@pytest.mark.parametrize("name", ["bad/name", "bad\\name", "file:stream", "NUL", "x\x00y"])
def test_refuses_unsafe_names(name: str) -> None:
    with pytest.raises(InvalidDirectoryRecords):
        directory_names(record(name))


@pytest.mark.parametrize(("offset", "length"), [(1, 2), (112, 40), (4096, 2), (0, 1), (0, 0)])
def test_refuses_bad_offsets_and_name_lengths(offset: int, length: int) -> None:
    value = bytearray(record("x"))
    struct.pack_into("<I", value, 0, offset)
    struct.pack_into("<I", value, 60, length)
    with pytest.raises(InvalidDirectoryRecords):
        directory_names(bytes(value))


def test_refuses_truncation_and_invalid_utf16() -> None:
    with pytest.raises(InvalidDirectoryRecords):
        directory_names(b"\x00" * 103)
    value = bytearray(record("x"))
    value[104:106] = b"\x00\xd8"
    with pytest.raises(InvalidDirectoryRecords):
        directory_names(bytes(value))
