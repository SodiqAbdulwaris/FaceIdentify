"""How close unplaced faces look to the people already in the library, worked out when asked.

A face keeps the people it was compared with when its picture was processed. Someone named since is
not among them, so Faces to name compares again: naming one group of a person then offers that
person for their other groups. As in matching, a person's score is their most alike face.
"""

import uuid
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.identities.models import Identity, IdentityState
from backend.app.memory.models import Representation, RepresentationState

AT_A_TIME = 4096  # known faces compared at once: 64 MB for 4,000 unplaced ones


def likeness_to_people(
    session: Session, space_id: uuid.UUID, vectors: NDArray[np.float32]
) -> tuple[list[uuid.UUID], NDArray[np.float32]]:
    """The active identities with a face in this space, and each row's score for each of them.

    shortcut: reads every placed face of the space (for 4,000 unplaced ones: 1.3 s and 80 MB with
    20,000 faces of 5,000 people, 4.3 s and 320 MB with 50,000 of 20,000); ask the index for the
    nearest ones when libraries grow past that."""
    rows = session.execute(
        select(Representation.identity_id, Representation.vector)
        .join(Identity, Identity.id == Representation.identity_id)
        .where(
            Representation.representation_space_id == space_id,
            Representation.state == RepresentationState.ACTIVE,
            Representation.vector.is_not(None),
            Identity.state == IdentityState.ACTIVE,
        )
        .order_by(Representation.identity_id)
        .execution_options(yield_per=AT_A_TIME)
    ).tuples()
    faces = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
    people: list[uuid.UUID] = []
    scores: list[NDArray[np.float32]] = []
    for part in rows.partitions():
        blob = b"".join(vector for _, vector in part if vector is not None)
        known = np.frombuffer(blob, dtype="<f4").astype(np.float32).reshape(len(part), -1)
        lengths = np.linalg.norm(known, axis=1)
        sound = np.isfinite(lengths) & (lengths > 0)  # (a damaged one says nothing about anyone)
        owners = [owner for (owner, _), ok in zip(part, sound, strict=True) if ok]
        if not owners:
            continue
        alike = faces @ (known[sound] / lengths[sound, None]).T
        starts = [i for i, owner in enumerate(owners) if i == 0 or owner != owners[i - 1]]
        best = np.maximum.reduceat(alike, starts, axis=1)
        for column, start in enumerate(starts):
            owner = owners[start]
            assert owner is not None  # (joined to its identity)
            if people and people[-1] == owner:  # (their faces run on from the part before)
                scores[-1] = np.maximum(scores[-1], best[:, column])
            else:
                people.append(owner)
                scores.append(best[:, column])
    if not scores:
        return [], np.empty((len(vectors), 0), dtype=np.float32)
    return people, np.stack(scores, axis=1)


def closest(
    people: Sequence[uuid.UUID], scores: NDArray[np.float32], count: int
) -> list[tuple[uuid.UUID, float]]:
    """The `count` people one face looks most like, best first."""
    best = np.argsort(-scores, kind="stable")[:count]
    return [(people[i], float(scores[i])) for i in best]
