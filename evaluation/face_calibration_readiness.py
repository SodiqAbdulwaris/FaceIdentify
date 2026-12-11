"""Count explicitly reviewed image faces without changing a FaceIdentify library.

    uv run python -m evaluation.face_calibration_readiness --library 'C:/absolute/library/path'

Only aggregate counts are printed. This does not fit a calibration model or enable a policy.
"""

import argparse
import hashlib
import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from backend.app.memory.index_coordinator import decode_vector
from backend.infrastructure.storage.layout import _KEY
from backend.infrastructure.storage.local_handle import open_local_file
from evaluation.face_pair_evaluation import ConfirmedFace, evaluate_pairs
from evaluation.local_audit_snapshot import audit_snapshot

REVIEW_ACTIONS = {"CONFIRM", "REASSIGN", "SEPARATE", "RESOLVE", "RESOLVE_NEW"}


def _unchanged(
    root: Path,
    mode: str,
    key: str | None,
    external: str | None,
    digest: bytes | None,
    size: int | None,
) -> bool:
    if digest is None or size is None:
        return False
    try:
        if mode == "MANAGED" and key:
            match = _KEY.fullmatch(key)
            if match is None:
                return False
            path = root / match.group(1) / match.group(2)
        elif mode == "REFERENCED" and external:
            path = Path(external)
        else:
            return False
        with open_local_file(path) as (stream, _):
            hasher = hashlib.sha256()
            count = 0
            while chunk := stream.read(1024 * 1024):
                count += len(chunk)
                hasher.update(chunk)
        return count == size and hasher.digest() == digest
    except (OSError, ValueError):
        return False


def _matches_current_identity(connection: sqlite3.Connection, row: sqlite3.Row) -> bool:
    current = row["identity_id"]
    previous = row["subject_identity_id"]
    if current is None or previous is None:
        return False
    split = connection.execute(
        """SELECT 1 FROM evidence e
           JOIN evidence_representations er ON er.evidence_id=e.id
           WHERE er.representation_id=? AND er.role='SUBJECT' AND e.kind='IDENTITY_SPLIT'
             AND e.created_at >= ? LIMIT 1""",
        (row["representation_id"], row["created_at"]),
    ).fetchone()
    if split:
        return False
    if current == previous:
        return True
    seen: set[str] = set()
    after = row["created_at"]
    while previous != current:
        if previous in seen:
            return False
        seen.add(previous)
        merge = connection.execute(
            """SELECT l.to_identity_id, e.created_at, e.id
               FROM identities i JOIN identity_lineage l ON l.from_identity_id=i.id
               JOIN evidence e ON e.id=l.evidence_id
               JOIN evidence_representations er ON er.evidence_id=e.id
               WHERE i.id=? AND i.state='MERGED' AND i.merged_into_identity_id=l.to_identity_id
                 AND l.kind='MERGED_INTO' AND e.kind='IDENTITY_MERGED'
                 AND e.subject_identity_id=i.id AND e.superseded_at IS NULL
                 AND er.representation_id=? AND er.role='SUBJECT'""",
            (previous, row["representation_id"]),
        ).fetchall()
        if len(merge) != 1 or merge[0][1] <= after:
            return False
        previous, after, _ = merge[0]
    return True


def audit_library(root: Path, threshold: float | None = None) -> dict[str, Any]:
    """Read a consistent SQLite snapshot; accept only explicit, current correction evidence."""
    if not root.is_absolute():
        raise ValueError("An absolute library path is required; close FaceIdentify first.")
    database = root / "database" / "library.db"
    latest: dict[str, sqlite3.Row] = {}
    ambiguous: set[str] = set()
    with audit_snapshot(database) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        rows = connection.execute(
            """SELECT e.id AS evidence_id, e.created_at, e.source_id AS evidence_source,
                      e.subject_identity_id, e.payload_json, e.superseded_at,
                      r.id AS representation_id, r.identity_id, r.state AS representation_state,
                      r.representation_space_id, r.vector, r.vector_dimension,
                      sp.state AS space_state, sp.metric, sp.normalization,
                      sp.dimension AS space_dimension,
                      o.id AS observation_id, o.source_id, o.state AS observation_state,
                      s.kind AS source_kind, s.state AS source_state,
                      a.storage_mode, a.storage_key, a.external_path, a.sha256, a.size_bytes,
                      i.state AS identity_state
               FROM evidence e
               JOIN evidence_representations er ON er.evidence_id=e.id AND er.role='SUBJECT'
               JOIN representations r ON r.id=er.representation_id
               JOIN representation_spaces sp ON sp.id=r.representation_space_id
               JOIN observations o ON o.id=r.observation_id
               JOIN sources s ON s.id=o.source_id
               LEFT JOIN artifacts a ON a.id=s.original_artifact_id
               LEFT JOIN identities i ON i.id=r.identity_id
               WHERE e.kind='USER_CORRECTION'
               ORDER BY e.created_at, e.id"""
        )
        for row in rows:
            representation = row["representation_id"]
            prior = latest.get(representation)
            if prior is not None and prior["created_at"] == row["created_at"]:
                ambiguous.add(representation)
            else:
                ambiguous.discard(representation)
            latest[representation] = row

        verified_sources: dict[str, bool] = {}
        labels: list[tuple[str, str, bytes, str]] = []
        faces: list[ConfirmedFace] = []
        excluded: set[str] = set()
        confirmed: set[str] = set()
        for row in latest.values():
            try:
                action = json.loads(row["payload_json"]).get("action")
            except (TypeError, ValueError, AttributeError):
                excluded.add(row["observation_id"])
                continue
            if (
                action not in REVIEW_ACTIONS
                or row["representation_id"] in ambiguous
                or row["superseded_at"] is not None
                or not _matches_current_identity(connection, row)
                or row["source_id"] != row["evidence_source"]
                or row["representation_state"] != "ACTIVE"
                or row["observation_state"] != "ACTIVE"
                or row["source_state"] != "ACTIVE"
                or row["source_kind"] != "IMAGE"
                or row["identity_state"] != "ACTIVE"
                or row["space_state"] != "ACTIVE"
                or row["metric"] != "COSINE"
                or row["normalization"] != "L2_NORMALIZED"
                or row["space_dimension"] != row["vector_dimension"]
            ):
                excluded.add(row["observation_id"])
                continue
            source = row["source_id"]
            if source not in verified_sources:
                verified_sources[source] = _unchanged(
                    root,
                    row["storage_mode"],
                    row["storage_key"],
                    row["external_path"],
                    row["sha256"],
                    row["size_bytes"],
                )
            digest = row["sha256"]
            if not verified_sources[source] or digest is None:
                excluded.add(row["observation_id"])
                continue
            try:
                vector = decode_vector(row["vector"], row["vector_dimension"])
            except (TypeError, ValueError):
                excluded.add(row["observation_id"])
                continue
            if not np.isclose(np.linalg.norm(vector), 1, rtol=1e-4, atol=1e-4):
                excluded.add(row["observation_id"])
                continue
            labels.append((row["identity_id"], source, digest, row["representation_space_id"]))
            confirmed.add(row["observation_id"])
            faces.append(
                ConfirmedFace(row["identity_id"], digest, row["representation_space_id"], vector)
            )

    sources_by_identity: dict[str, set[bytes]] = defaultdict(set)
    identities_by_source: dict[bytes, set[str]] = defaultdict(set)
    for identity, _source, digest, _space in labels:
        sources_by_identity[identity].add(digest)
        identities_by_source[digest].add(identity)
    result = {
        "confirmed_faces": len(confirmed),
        "confirmed_identities": len(sources_by_identity),
        "verified_photographs": len(identities_by_source),
        "identities_with_cross_photo_confirmations": sum(
            len(sources) >= 2 for sources in sources_by_identity.values()
        ),
        "photos_with_multiple_confirmed_identities": sum(
            len(identities) >= 2 for identities in identities_by_source.values()
        ),
        "representation_spaces": len({space for _, _, _, space in labels}),
        "excluded_stale_or_unverified_faces": len(excluded - confirmed),
        "calibration_performed": False,
        "next_steps": [
            "Confirm the same people in different photos, including difficult lookalikes.",
            "Reserve different people and photo sessions for an independent holdout.",
            "A mathematical minimum is four identities, six verified faces and two "
            "identity/photo-disjoint components; that is not enough to validate calibration.",
        ],
        "blockers": [
            "No independent identity- and session-disjoint calibration and test splits supplied.",
            "No independently verified acceptance error budgets supplied.",
        ]
        + (
            ["No identity has confirmed faces in two distinct photographs."]
            if not any(len(sources) >= 2 for sources in sources_by_identity.values())
            else []
        ),
    }
    if threshold is not None:
        result["pairwise_evaluation"] = evaluate_pairs(faces, threshold)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True, type=Path)
    parser.add_argument(
        "--threshold", type=float, help="raw cosine point to measure, not calibrate"
    )
    args = parser.parse_args()
    print(json.dumps(audit_library(args.library, args.threshold), indent=2))


if __name__ == "__main__":
    main()
