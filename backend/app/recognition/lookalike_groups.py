"""Which unplaced faces look alike enough to be shown together (Faces to name).

A group is a suggestion drawn on screen from face vectors that are already stored. It is never
saved: nobody is named until a person says so. A similarity score says how close two faces look to
the model; it is not the probability that they are the same person, so the rule is deliberately
strict. A group that mixes two people mislabels every face someone names from it without looking,
while a person split over two groups only costs a second click.

The rule: faces are first set apart by the person the app already suggested for them (none counts
as one set); inside a set, two faces join only if every face in both groups is at least `LIMIT`
alike (no chains) and no two faces come from one picture. Pairs are tried most alike first, ties
by id, and the faces are put in id order first, so the same faces always give the same groups.
"""

import uuid
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

# Chosen from the measurement in evaluation/measure_lookalike_groups.py (see the implementation
# entry of 2026-12-29): strict on purpose, since a split costs a click and a mixed group a mistake.
LIMIT = 0.55


@dataclass(frozen=True)
class Face:
    id: uuid.UUID  # the representation
    source_id: uuid.UUID  # the picture it was found in
    vector: NDArray[np.float32]
    suggested: uuid.UUID | None  # the identity the app already suggested, if any


@dataclass(frozen=True)
class Group:
    suggested: uuid.UUID | None
    faces: tuple[Face, ...]


def lookalike_groups(faces: list[Face], limit: float = LIMIT) -> list[Group]:
    """The groups, biggest first (ties by the lowest face id). Every face is in exactly one."""
    sets: dict[uuid.UUID | None, list[Face]] = {}
    for face in sorted(faces, key=lambda f: f.id.int):
        sets.setdefault(face.suggested, []).append(face)
    groups = [
        Group(suggested, tuple(members))
        for suggested, together in sets.items()
        for members in _alike(together, limit)
    ]
    return sorted(groups, key=lambda g: (-len(g.faces), g.faces[0].id.int))


def _alike(faces: list[Face], limit: float) -> list[list[Face]]:
    vectors = np.stack([f.vector for f in faces]).astype(np.float32)
    lengths = np.linalg.norm(vectors, axis=1)
    if not np.isfinite(lengths).all() or (lengths == 0).any():
        raise ValueError("a face vector must be finite and not zero")
    vectors /= lengths[:, None]
    score = vectors @ vectors.T
    first, second = np.nonzero(np.triu(score >= limit, 1))
    order = np.lexsort((second, first, -score[first, second]))  # best first, then by position

    members = [[i] for i in range(len(faces))]
    pictures = [{f.source_id} for f in faces]
    group_of = list(range(len(faces)))
    for i, j in zip(first[order].tolist(), second[order].tolist(), strict=True):
        a, b = group_of[i], group_of[j]
        if a == b or pictures[a] & pictures[b]:
            continue
        if (score[np.ix_(members[a], members[b])] < limit).any():
            continue  # one pair in the two groups is not alike enough
        members[a] += members[b]
        pictures[a] |= pictures[b]
        for k in members[b]:
            group_of[k] = a
        members[b] = []
    return [[faces[i] for i in sorted(group)] for group in members if group]
