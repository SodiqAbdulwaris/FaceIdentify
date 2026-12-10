import hashlib
import json
import sqlite3
import struct
from pathlib import Path

import pytest

from evaluation.face_calibration_readiness import audit_library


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
    with library(tmp_path) as db:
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
    with library(tmp_path) as db:
        add_face(db, tmp_path, 1, "a", b"photo")
    connections: list[sqlite3.Connection] = []
    original_connect = sqlite3.connect

    class TrackedConnection(sqlite3.Connection):
        def close(self) -> None:
            connections.append(self)
            super().close()

    def connect(*args: object, **kwargs: object) -> sqlite3.Connection:
        return original_connect(*args, **kwargs, factory=TrackedConnection)  # type: ignore[arg-type]

    monkeypatch.setattr(sqlite3, "connect", connect)
    audit_library(tmp_path)
    assert len(connections) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connections[0].execute("SELECT 1")


def test_latest_correction_must_match_current_identity_and_source(tmp_path: Path) -> None:
    with library(tmp_path) as db:
        add_face(db, tmp_path, 1, "a", b"photo")
        db.execute("UPDATE representations SET identity_id='other' WHERE id='r1'")
        db.commit()
    report = audit_library(tmp_path)
    assert report["confirmed_faces"] == 0
    assert report["excluded_stale_or_unverified_faces"] == 1
    assert any("two distinct photographs" in blocker for blocker in report["blockers"])


def test_a_later_split_invalidates_confirmation_even_after_merge_back(tmp_path: Path) -> None:
    with library(tmp_path) as db:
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
    with library(tmp_path) as db:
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
    with library(tmp_path) as db:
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
    with library(tmp_path) as db:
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
    with sqlite3.connect(tmp_path / "database" / "library.db") as db:
        db.execute(
            "INSERT INTO evidence VALUES "
            "('split', NULL, 'new', '{}', NULL, 'IDENTITY_SPLIT', '9998')"
        )
        db.execute("INSERT INTO evidence_representations VALUES ('split', 'r1', 'SUBJECT')")
        db.commit()
    assert audit_library(tmp_path)["confirmed_faces"] == 0


def test_audit_follows_a_corroborated_merge_chain(tmp_path: Path) -> None:
    with library(tmp_path) as db:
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
    with sqlite3.connect(tmp_path / "database" / "library.db") as db:
        db.execute("UPDATE evidence SET created_at='0000' WHERE id='merge2'")
        db.commit()
    assert audit_library(tmp_path)["confirmed_faces"] == 0
