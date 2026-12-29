"""Which unplaced faces look alike enough to be shown together (Faces to name).

A group is a suggestion drawn on screen from face vectors that are already stored. It is never
saved: nobody is named until a person says so. A similarity score says how close two faces look to
the model; it is not the probability that they are the same person, so the rule is deliberately
strict. A group that mixes two people mislabels every face someone names from it without looking,
while a person split over two groups only costs a second click.

Likeness alone decides the groups: two faces join only if every face in both groups is at least
`LIMIT` alike (no chains) and no two faces come from one picture. Pairs are tried most alike first,
ties by id, and the faces are put in id order first, so the same faces always give the same groups.
What recognition suggested for a face never enters: an abstention keeps every candidate it
considered, however weak, so one stranger's faces each carry a different faint suggestion, and
grouping by it would split them.

Afterwards a group is offered a person only through `group_suggestion`: the one person at least
half its faces clearly resemble, and nobody if they disagree.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

# Chosen from the measurement in evaluation/measure_lookalike_groups.py (see the implementation
# entry of 2026-12-29): strict on purpose, since a split costs a click and a mixed group a mistake.
LIMIT = 0.55
ROUNDING = 1e-9  # a lead of 0.60 - 0.50 is 0.0999...98 in floating point and must count as 0.10


@dataclass(frozen=True)
class Face:
    id: uuid.UUID  # the representation
    source_id: uuid.UUID  # the picture it was found in
    vector: NDArray[np.float32]


@dataclass(frozen=True)
class Hint:
    """What a face's abstention kept about one person: how close it looked to them."""

    identity_id: uuid.UUID
    similarity: float


def lookalike_groups(faces: list[Face], limit: float = LIMIT) -> list[list[Face]]:
    """The groups, biggest first (ties by the lowest face id). Every face is in exactly one."""
    ordered = sorted(faces, key=lambda f: f.id.int)
    groups = _alike(ordered, limit) if ordered else []
    return sorted(groups, key=lambda g: (-len(g), g[0].id.int))


def group_suggestion(
    hints: Sequence[Sequence[Hint]], *, match_threshold: float, margin: float
) -> uuid.UUID | None:
    """The person to offer a group, or None. `hints` holds each face's hints, best first.

    A face clearly resembles someone by the test automatic matching already uses (the owner-approved
    policy): its best hint reaches `match_threshold` and leads the next person by `margin`. The
    group is offered that person if every clear face names the same one and at least half the
    group's faces do. Faces that resemble nobody clearly are neither for nor against, but too few
    clear faces offer nothing, and a clear disagreement (Ada for some, Ben for others) offers
    nobody rather than hide it. The half is a judgement, not a measurement."""
    clear = [
        face[0].identity_id
        for face in hints
        if face
        and face[0].similarity >= match_threshold
        and (len(face) == 1 or face[0].similarity - face[1].similarity >= margin - ROUNDING)
    ]
    people = set(clear)
    if len(people) != 1 or 2 * len(clear) < len(hints):
        return None
    return people.pop()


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
