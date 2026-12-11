import hashlib
import json
import os
import sqlite3
import struct
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, BinaryIO

import pytest

from evaluation import face_calibration_readiness, local_audit_snapshot
from evaluation.face_calibration_readiness import audit_library


@pytest.fixture(autouse=True)
def synthetic_non_windows_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep logic tests portable; Windows tests exercise the actual local boundary."""
    if os.name == "nt":
        return

    @contextmanager
    def open_fixture(path: Path) -> Iterator[tuple[BinaryIO, Path]]:
        with path.open("rb") as stream:
            yield stream, path.parent

    def no_sidecars(parent: Path, names: tuple[str, ...]) -> None:
        if any((parent / name).exists() for name in names):
            raise ValueError("database sidecar exists")

    monkeypatch.setattr(face_calibration_readiness, "open_local_file", open_fixture)
    monkeypatch.setattr(local_audit_snapshot, "open_local_file", open_fixture)
    monkeypatch.setattr(local_audit_snapshot, "ensure_absent", no_sidecars)


def library(root: Path) -> sqlite3.Connection:
    (root / "database").mkdir()
    db = sqlite3.connect(root / "database" / "library.db")
    db.executescript(
        """
        CREATE TABLE evidence (id TEXT, source_id TEXT, subject_identity_id TEXT,
            payload_json TEXT, superseded_at TEXT, kind TEXT, created_at TEXT);
        CREATE TABLE evidence_representations (evidence_id TEXT, representation_id TEXT, role TEXT);
        CREATE TABLE representations (id TEXT, identity_id TEXT, state TEXT,
            representation_space_id TEXT, observation_id TEXT,
            vector BLOB, vector_dimension INTEGER);
        CREATE TABLE representation_spaces (id TEXT, state TEXT, metric TEXT,
            normalization TEXT, dimension INTEGER);
        CREATE TABLE observations (id TEXT, source_id TEXT, state TEXT);
        CREATE TABLE sources (id TEXT, kind TEXT, state TEXT, original_artifact_id TEXT);
        CREATE TABLE artifacts (id TEXT, storage_mode TEXT, storage_key TEXT, external_path TEXT,
            sha256 BLOB, size_bytes INTEGER);
        CREATE TABLE identities (id TEXT PRIMARY KEY, state TEXT, merged_into_identity_id TEXT);
        CREATE TABLE identity_lineage (from_identity_id TEXT, to_identity_id TEXT,
            kind TEXT, evidence_id TEXT);
        INSERT INTO representation_spaces VALUES ('space', 'ACTIVE', 'COSINE', 'L2_NORMALIZED', 2);
        """
    )
    return db


def add_face(
    db: sqlite3.Connection,
    root: Path,
    number: int,
    identity: str,
    content: bytes,
    *,
    reviewed: bool = True,
) -> None:
    photo = root / f"{number}.jpg"
    photo.write_bytes(content)
    source, artifact, observation, rep = (f"{prefix}{number}" for prefix in "saor")
    db.execute("INSERT OR IGNORE INTO identities VALUES (?, 'ACTIVE', NULL)", (identity,))
    db.execute(
        "INSERT INTO artifacts VALUES (?, 'REFERENCED', NULL, ?, ?, ?)",
        (artifact, str(photo), hashlib.sha256(content).digest(), len(content)),
    )
    db.execute("INSERT INTO sources VALUES (?, 'IMAGE', 'ACTIVE', ?)", (source, artifact))
    db.execute("INSERT INTO observations VALUES (?, ?, 'ACTIVE')", (observation, source))
    db.execute(
        "INSERT INTO representations VALUES (?, ?, 'ACTIVE', 'space', ?, ?, 2)",
        (rep, identity, observation, struct.pack("<ff", 1.0, 0.0)),
    )
    if reviewed:
        evidence = f"e{number}"
        db.execute(
            "INSERT INTO evidence VALUES (?, ?, ?, ?, NULL, 'USER_CORRECTION', ?)",
            (evidence, source, identity, json.dumps({"action": "CONFIRM"}), f"{number:04}"),
        )
        db.execute("INSERT INTO evidence_representations VALUES (?, ?, 'SUBJECT')", (evidence, rep))
    db.commit()


def test_audit_counts_only_confirmed_faces_and_checks_photo_hashes(tmp_path: Path) -> None:
    with closing(library(tmp_path)) as db:
        add_face(db, tmp_path, 1, "a", b"first")
        add_face(db, tmp_path, 2, "a", b"second")
        add_face(db, tmp_path, 3, "b", b"first")
        add_face(db, tmp_path, 4, "c", b"unreviewed", reviewed=False)
        add_face(db, tmp_path, 5, "d", b"changed")
    (tmp_path / "5.jpg").write_bytes(b"tampered")

    report = audit_library(tmp_path)
    assert report["confirmed_faces"] == 3
    assert report["confirmed_identities"] == 2
    assert report["verified_photographs"] == 2
    assert report["identities_with_cross_photo_confirmations"] == 1
    assert report["photos_with_multiple_confirmed_identities"] == 1
    assert report["excluded_stale_or_unverified_faces"] == 1
    assert report["calibration_performed"] is False
    assert '"a"' not in json.dumps(report)


def test_audit_closes_its_database_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(library(tmp_path)) as db:
        add_face(db, tmp_path, 1, "a", b"photo")
    connections: list[sqlite3.Connection] = []
    original_connect = sqlite3.connect

    class TrackedConnection(sqlite3.Connection):
        def close(self) -> None:
            connections.append(self)
            super().close()

    def connect(database: str) -> sqlite3.Connection:
        assert database == ":memory:"
        return original_connect(database, factory=TrackedConnection)

    monkeypatch.setattr(sqlite3, "connect", connect)
    audit_library(tmp_path)
    assert len(connections) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connections[0].execute("SELECT 1")


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_audit_refuses_database_sidecars_before_connect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    with closing(library(tmp_path)):
        pass
    (tmp_path / "database" / ("library.db" + suffix)).write_bytes(b"synthetic")

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("SQLite must not be opened")

    monkeypatch.setattr(sqlite3, "connect", forbidden)
    with pytest.raises(ValueError, match="sidecar"):
        audit_library(tmp_path)


def test_audit_does_not_change_closed_wal_mode_database(tmp_path: Path) -> None:
    with closing(library(tmp_path)) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        add_face(db, tmp_path, 1, "a", b"fixture")
    database = tmp_path / "database" / "library.db"
    before = database.read_bytes()
    assert before[18:20] == b"\x02\x02"
    assert audit_library(tmp_path)["confirmed_faces"] == 1
    assert database.read_bytes() == before


def test_snapshot_denies_attach_and_bounds_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(library(tmp_path)):
        pass
    database = tmp_path / "database" / "library.db"
    with local_audit_snapshot.audit_snapshot(database) as snapshot:
        with pytest.raises(sqlite3.DatabaseError, match="authorized"):
            snapshot.execute("ATTACH DATABASE ':memory:' AS other")
    monkeypatch.setattr(local_audit_snapshot, "MAX_DATABASE_BYTES", 100)
    with pytest.raises(ValueError, match="size limit"):
        audit_library(tmp_path)


def test_snapshot_refuses_invalid_header(tmp_path: Path) -> None:
    database = tmp_path / "database" / "library.db"
    database.parent.mkdir()
    database.write_bytes(b"not a database")
    with pytest.raises(ValueError, match="header"):
        audit_library(tmp_path)


@pytest.mark.parametrize("page_size", [512, 4096, 65536])
def test_snapshot_preserves_rows_for_different_page_sizes(tmp_path: Path, page_size: int) -> None:
    database = tmp_path / "snapshot.db"
    with closing(sqlite3.connect(database)) as writer:
        writer.execute(f"PRAGMA page_size={page_size}")
        writer.execute("CREATE TABLE example (value TEXT)")
        writer.execute("INSERT INTO example VALUES ('fixture')")
        writer.commit()
    before = database.read_bytes()
    with local_audit_snapshot.audit_snapshot(database) as snapshot:
        assert snapshot.execute("SELECT value FROM example").fetchone() == ("fixture",)
        with pytest.raises(sqlite3.OperationalError):
            snapshot.execute("SELECT load_extension('unavailable')")
    assert database.read_bytes() == before


def test_relative_library_path_is_refused_before_any_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("relative paths must not be opened")

    monkeypatch.setattr(local_audit_snapshot, "open_local_file", forbidden)
    monkeypatch.setattr(sqlite3, "connect", forbidden)
    with pytest.raises(ValueError, match="absolute library path"):
        audit_library(Path("relative/library"))


@pytest.mark.skipif(os.name != "nt", reason="Windows drive mappings")
@pytest.mark.parametrize("mapping", [r"\Device\Mup\server\share", r"\??\C:\alias"])
def test_mapped_or_aliased_library_is_refused_before_open(
    monkeypatch: pytest.MonkeyPatch, mapping: str
) -> None:
    from backend.infrastructure.storage import local_handle

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("mapped or aliased paths must not be opened")

    monkeypatch.setattr(local_handle, "_query_dos_device", lambda _: mapping)
    monkeypatch.setattr(local_handle, "_open", forbidden)
    monkeypatch.setattr(sqlite3, "connect", forbidden)
    with pytest.raises(ValueError, match="direct local volume"):
        audit_library(Path(r"Z:\library"))


@pytest.mark.skipif(os.name != "nt", reason="Windows handle boundary")
def test_linked_database_directory_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "library"
    root.mkdir()
    target = tmp_path / "target"
    target.mkdir()
    (target / "library.db").write_bytes(b"fixture")
    try:
        (root / "database").symlink_to(target, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Creating a directory symlink is unavailable: {error}")
    with pytest.raises(ValueError, match="Links"):
        audit_library(root)


@pytest.mark.skipif(os.name != "nt", reason="Windows handle boundary")
def test_linked_sidecar_is_refused(tmp_path: Path) -> None:
    with closing(library(tmp_path)):
        pass
    target = tmp_path / "target"
    target.write_bytes(b"fixture")
    try:
        (tmp_path / "database" / "library.db-wal").symlink_to(target)
    except OSError as error:
        pytest.skip(f"Creating a file symlink is unavailable: {error}")
    with pytest.raises(ValueError, match="sidecar"):
        audit_library(tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing semantics")
def test_audit_refuses_open_sqlite_writer(tmp_path: Path) -> None:
    with closing(library(tmp_path)):
        with pytest.raises(PermissionError):
            audit_library(tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="Windows path semantics")
def test_network_referenced_photo_is_excluded_before_any_network_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.infrastructure.storage import local_handle

    with closing(library(tmp_path)) as db:
        add_face(db, tmp_path, 1, "a", b"fixture")
        db.execute(
            "UPDATE artifacts SET external_path=? WHERE id='a1'",
            (r"\\example.invalid\share\image.jpg",),
        )
        db.commit()
    platform: Any = local_handle
    original = platform._open
    names: list[str] = []

    def observed(parent: int | None, name: str, *, exclusive_write: bool) -> int:
        names.append(name)
        return int(original(parent, name, exclusive_write=exclusive_write))

    monkeypatch.setattr(local_handle, "_open", observed)
    report = audit_library(tmp_path)
    assert report["confirmed_faces"] == 0
    assert report["excluded_stale_or_unverified_faces"] == 1
    assert not any("example.invalid" in name for name in names)


@pytest.mark.skipif(os.name != "nt", reason="UNC paths are Windows-specific")
def test_audit_rejects_unc_before_filesystem_or_sqlite_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.infrastructure.storage import local_path

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("UNC root must be rejected before access")

    monkeypatch.setattr(local_path, "_entry", forbidden)
    monkeypatch.setattr(sqlite3, "connect", forbidden)
    with pytest.raises(ValueError, match="absolute local path"):
        audit_library(Path(r"\\example.invalid\share\library"))


def test_latest_correction_must_match_current_identity_and_source(tmp_path: Path) -> None:
    with closing(library(tmp_path)) as db:
        add_face(db, tmp_path, 1, "a", b"photo")
        db.execute("UPDATE representations SET identity_id='other' WHERE id='r1'")
        db.commit()
    report = audit_library(tmp_path)
    assert report["confirmed_faces"] == 0
    assert report["excluded_stale_or_unverified_faces"] == 1
    assert any("two distinct photographs" in blocker for blocker in report["blockers"])


def test_a_later_split_invalidates_confirmation_even_after_merge_back(tmp_path: Path) -> None:
    with closing(library(tmp_path)) as db:
        add_face(db, tmp_path, 1, "original", b"photo")
        db.execute(
            "INSERT INTO evidence VALUES "
            "('split', NULL, 'original', '{}', NULL, 'IDENTITY_SPLIT', '9998')"
        )
        db.execute("INSERT INTO evidence_representations VALUES ('split', 'r1', 'SUBJECT')")
        db.commit()
    report = audit_library(tmp_path)
    assert report["confirmed_faces"] == 0
    assert report["excluded_stale_or_unverified_faces"] == 1


def test_multiple_spaces_do_not_count_one_observation_twice(tmp_path: Path) -> None:
    with closing(library(tmp_path)) as db:
        add_face(db, tmp_path, 1, "a", b"photo")
        db.execute(
            "INSERT INTO representation_spaces VALUES "
            "('second', 'ACTIVE', 'COSINE', 'L2_NORMALIZED', 2)"
        )
        db.execute(
            "INSERT INTO representations VALUES ('r2', 'a', 'ACTIVE', 'second', 'o1', ?, 2)",
            (struct.pack("<ff", 1.0, 0.0),),
        )
        db.execute("INSERT INTO evidence_representations VALUES ('e1', 'r2', 'SUBJECT')")
        db.commit()
    report = audit_library(tmp_path)
    assert report["confirmed_faces"] == 1
    assert report["representation_spaces"] == 2


def test_equal_time_split_or_corrections_are_not_assumed_ordered(tmp_path: Path) -> None:
    with closing(library(tmp_path)) as db:
        add_face(db, tmp_path, 1, "a", b"first")
        add_face(db, tmp_path, 2, "b", b"second")
        db.execute(
            "INSERT INTO evidence VALUES "
            "('a-split', NULL, 'a', '{}', NULL, 'IDENTITY_SPLIT', '0001')"
        )
        db.execute("INSERT INTO evidence_representations VALUES ('a-split', 'r1', 'SUBJECT')")
        db.execute(
            "INSERT INTO evidence VALUES (?, 's2', 'b', ?, NULL, 'USER_CORRECTION', '0002')",
            ("a-correction", json.dumps({"action": "CONFIRM"})),
        )
        db.execute("INSERT INTO evidence_representations VALUES ('a-correction', 'r2', 'SUBJECT')")
        db.commit()
    report = audit_library(tmp_path)
    assert report["confirmed_faces"] == 0
    assert report["excluded_stale_or_unverified_faces"] == 2


def test_audit_accepts_only_confirmed_faces_with_verified_merge_lineage(tmp_path: Path) -> None:
    with closing(library(tmp_path)) as db:
        add_face(db, tmp_path, 1, "old", b"first")
        add_face(db, tmp_path, 2, "old", b"second")
        db.execute("INSERT INTO identities VALUES ('new', 'ACTIVE', NULL)")
        db.execute(
            "UPDATE identities SET state='MERGED', merged_into_identity_id='new' WHERE id='old'"
        )
        db.execute("UPDATE representations SET identity_id='new'")
        db.execute(
            "INSERT INTO evidence VALUES "
            "('merge', NULL, 'old', '{}', NULL, 'IDENTITY_MERGED', '9999')"
        )
        db.execute("INSERT INTO identity_lineage VALUES ('old', 'new', 'MERGED_INTO', 'merge')")
        db.execute("INSERT INTO evidence_representations VALUES ('merge', 'r1', 'SUBJECT')")
        db.commit()
    report = audit_library(tmp_path)
    assert report["confirmed_faces"] == 1
    assert report["excluded_stale_or_unverified_faces"] == 1
    with closing(sqlite3.connect(tmp_path / "database" / "library.db")) as db:
        db.execute(
            "INSERT INTO evidence VALUES "
            "('split', NULL, 'new', '{}', NULL, 'IDENTITY_SPLIT', '9998')"
        )
        db.execute("INSERT INTO evidence_representations VALUES ('split', 'r1', 'SUBJECT')")
        db.commit()
    assert audit_library(tmp_path)["confirmed_faces"] == 0


def test_audit_follows_a_corroborated_merge_chain(tmp_path: Path) -> None:
    with closing(library(tmp_path)) as db:
        add_face(db, tmp_path, 1, "first", b"photo")
        db.execute("INSERT INTO identities VALUES ('second', 'MERGED', 'third')")
        db.execute("INSERT INTO identities VALUES ('third', 'ACTIVE', NULL)")
        db.execute(
            "UPDATE identities SET state='MERGED', merged_into_identity_id='second' "
            "WHERE id='first'"
        )
        db.execute("UPDATE representations SET identity_id='third'")
        for origin, target, evidence, time in (
            ("first", "second", "merge1", "9000"),
            ("second", "third", "merge2", "9001"),
        ):
            db.execute(
                "INSERT INTO evidence VALUES (?, NULL, ?, '{}', NULL, 'IDENTITY_MERGED', ?)",
                (evidence, origin, time),
            )
            db.execute(
                "INSERT INTO identity_lineage VALUES (?, ?, 'MERGED_INTO', ?)",
                (origin, target, evidence),
            )
            db.execute(
                "INSERT INTO evidence_representations VALUES (?, 'r1', 'SUBJECT')", (evidence,)
            )
        db.commit()
    assert audit_library(tmp_path)["confirmed_faces"] == 1
    with closing(sqlite3.connect(tmp_path / "database" / "library.db")) as db:
        db.execute("UPDATE evidence SET created_at='0000' WHERE id='merge2'")
        db.commit()
    assert audit_library(tmp_path)["confirmed_faces"] == 0
