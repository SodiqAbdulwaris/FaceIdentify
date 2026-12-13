"""Decode untrusted Windows FILE_ID_BOTH_DIR_INFO records, without opening paths."""

import struct

from backend.infrastructure.storage.local_path import is_device_component


class InvalidDirectoryRecords(ValueError):
    """The directory record buffer cannot be safely interpreted."""


def directory_names(buffer: bytes) -> list[str]:
    """Return names from one aligned record buffer; callers must verify opened children."""
    offset = 0
    names: list[str] = []
    while True:
        if len(buffer) - offset < 104:
            raise InvalidDirectoryRecords("Truncated directory record")
        next_offset = struct.unpack_from("<I", buffer, offset)[0]
        name_length = struct.unpack_from("<I", buffer, offset + 60)[0]
        end = offset + next_offset if next_offset else len(buffer)
        if (
            (next_offset and (next_offset % 8 or next_offset < 104 or end > len(buffer)))
            or name_length == 0
            or name_length % 2
            or offset + 104 + name_length > end
        ):
            raise InvalidDirectoryRecords("Invalid directory record bounds")
        try:
            name = buffer[offset + 104 : offset + 104 + name_length].decode("utf-16-le")
        except UnicodeDecodeError as error:
            raise InvalidDirectoryRecords("Invalid directory record name") from error
        if name not in (".", ".."):
            if any(char in name for char in "\\/\x00") or is_device_component(name):
                raise InvalidDirectoryRecords("Unsafe directory record name")
            names.append(name)
        if not next_offset:
            return names
        offset = end
