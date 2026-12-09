"""Diagnostic pairwise evaluation of explicitly confirmed faces; never a policy promotion."""

import hashlib
import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class ConfirmedFace:
    identity: str
    photo_digest: bytes
    space: str
    vector: NDArray[np.float32]


def evaluate_pairs(faces: list[ConfirmedFace], threshold: float) -> dict[str, object]:
    """Measure a caller-supplied raw-cosine point on identity/photo-disjoint splits.

    A photograph containing several reviewed identities keeps them in one split. Session and
    near-duplicate independence cannot be established from a byte digest and remain unverified.
    """
    if not math.isfinite(threshold) or not -1 <= threshold <= 1:
        raise ValueError("threshold must be a finite raw cosine between -1 and 1")
    if len(faces) > 4096:
        raise ValueError("at most 4096 reviewed faces may be evaluated at once")
    if len({face.space for face in faces}) > 1:
        return {"status": "insufficient", "reason": "multiple representation spaces"}
    if faces:
        shape = faces[0].vector.shape
        if len(shape) != 1 or not shape[0]:
            raise ValueError("vectors must be nonempty one-dimensional arrays")
        if any(
            not face.identity
            or len(face.photo_digest) != 32
            or face.vector.shape != shape
            or not np.isfinite(face.vector).all()
            or not np.isclose(np.linalg.norm(face.vector), 1, rtol=1e-4, atol=1e-4)
            for face in faces
        ):
            raise ValueError("faces require a label, photo hash and finite unit vector")

    identities = {face.identity for face in faces}
    parent = {identity: identity for identity in identities}

    def find(identity: str) -> str:
        while parent[identity] != identity:
            identity = parent[identity]
        return identity

    by_photo: dict[bytes, list[str]] = defaultdict(list)
    for face in faces:
        by_photo[face.photo_digest].append(face.identity)
    for photo_identities in by_photo.values():
        first = find(photo_identities[0])
        for identity in photo_identities[1:]:
            parent[find(identity)] = first
    components: dict[str, set[str]] = defaultdict(set)
    for identity in sorted(identities):
        components[find(identity)].add(identity)
    groups = sorted(
        components.values(),
        key=lambda group: hashlib.sha256("\0".join(sorted(group)).encode()).digest(),
    )
    if len(groups) < 2:
        return {"status": "insufficient", "reason": "cannot split identities and photos"}

    selection = set().union(*groups[::2])
    holdout = identities - selection
    splits = {"selection": selection, "holdout": holdout}
    output: dict[str, object] = {}
    enough = True
    for name, group in splits.items():
        selected = [face for face in faces if face.identity in group]
        same = different = false_matches = missed_matches = 0
        for left, right in combinations(selected, 2):
            if left.photo_digest == right.photo_digest:
                continue
            score = float(np.clip(np.dot(left.vector, right.vector), -1.0, 1.0))
            if left.identity == right.identity:
                same += 1
                missed_matches += score < threshold
            else:
                different += 1
                false_matches += score >= threshold
        enough = enough and same > 0 and different > 0
        output[name] = {
            "identities": len(group),
            "same_person_pairs": same,
            "different_person_pairs": different,
            "missed_matches": missed_matches,
            "false_matches": false_matches,
            "false_nonmatch_rate": missed_matches / same if same else None,
            "false_match_rate": false_matches / different if different else None,
        }
    return {
        "status": "diagnostic" if enough else "insufficient",
        "eligible_for_policy_promotion": False,
        "threshold": threshold,
        "score": "raw cosine, not a probability",
        "splits": output,
        "limitations": [
            "Pairs are correlated; these rates are not independent-person confidence intervals.",
            "Different identity labels are not independently adjudicated negative pairs.",
            "Sessions and near-duplicate photographs were not independently reviewed for leakage.",
            "Pairwise scores do not establish clustering quality or calibrated probabilities.",
        ],
    }
