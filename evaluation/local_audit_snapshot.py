"""Capture a closed Windows library database without letting SQLite open its path."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from backend.infrastructure.storage.local_handle import ensure_absent, open_local_file

MAX_DATABASE_BYTES = 128 * 1024 * 1024


@contextmanager
def audit_snapshot(database: Path) -> Iterator[sqlite3.Connection]:
    """Read a closed, checkpointed database into SQLite memory, refusing sidecars.

    The held database handle excludes ordinary SQLite writers. This is not a snapshot
    guarantee against an unrelated process independently creating or changing sidecars.
    """
    sidecars = tuple(database.name + suffix for suffix in ("-wal", "-shm", "-journal"))
    with open_local_file(database) as (stream, parent):
        ensure_absent(parent, sidecars)
        data = stream.read(MAX_DATABASE_BYTES + 1)
        ensure_absent(parent, sidecars)
        if len(data) > MAX_DATABASE_BYTES:
            raise ValueError("Library database exceeds the audit snapshot size limit.")
        if len(data) < 100 or data[:16] != b"SQLite format 3\x00":
            raise ValueError("Invalid SQLite database header.")
        page_size = int.from_bytes(data[16:18], "big")
        if page_size == 1:
            page_size = 65536
        if page_size < 512 or page_size > 65536 or page_size & (page_size - 1):
            raise ValueError("Invalid SQLite page size.")
        if len(data) % page_size or data[18:20] not in (b"\x01\x01", b"\x02\x02"):
            raise ValueError("Invalid or unsupported SQLite database format.")
        image = bytearray(data)
        image[18:20] = b"\x01\x01"
        # SQLite documents an extra 20 bytes of readable padding for malformed input.
        image.extend(bytes(20))
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.enable_load_extension(False)
            connection.deserialize(bytes(image))
            connection.execute("PRAGMA temp_store=MEMORY")
            connection.execute("PRAGMA query_only=ON")
            connection.set_authorizer(
                lambda action, _a, _b, _c, _d: (
                    sqlite3.SQLITE_DENY
                    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH)
                    else sqlite3.SQLITE_OK
                )
            )
            if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("SQLite database failed the integrity check.")
            yield connection
        ensure_absent(parent, sidecars)
