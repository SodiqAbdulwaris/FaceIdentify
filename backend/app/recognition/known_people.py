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
from backend.app.memory.index_coordinator import decode_vector
from backend.app.memory.models import Representation, RepresentationState

AT_A_TIME = 4096  # known faces compared at once: 64 MB for 4,000 unplaced ones


def likeness_to_people(
    session: Session, space_id: uuid.UUID, vectors: NDArray[np.float32]
) -> tuple[list[uuid.UUID], NDArray[np.float32]]:
    """The active identities with a face in this space, and each row's score for each of them.

    shortcut: reads every placed face of the space, about 2 KB each; ask the index for the nearest
    ones when libraries hold several hundred thousand."""
    rows = session.execute(
        select(Representation.identity_id, Representation.vector, Representation.vector_dimension)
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
    faces = _unit(vectors)
    people: list[uuid.UUID] = []
    scores: list[NDArray[np.float32]] = []
    for part in rows.partitions():
        owners = [owner for owner, _, _ in part]
        known = _unit(np.stack([decode_vector(v, d) for _, v, d in part if v is not None]))
        alike = faces @ known.T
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


def _unit(vectors: NDArray[np.float32]) -> NDArray[np.float32]:
    lengths: NDArray[np.float32] = np.linalg.norm(vectors, axis=1, keepdims=True)
    unit: NDArray[np.float32] = vectors / lengths
    return unit
