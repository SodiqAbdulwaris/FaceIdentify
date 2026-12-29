"""The rule that puts lookalike faces in one group on screen (Faces to name, B2 and B8)."""

import random
import time
import uuid

import numpy as np
import pytest
from numpy.typing import NDArray

from backend.app.recognition.lookalike_groups import LIMIT, Face, Group, lookalike_groups

NDIM = 8


def unit(*values: float) -> NDArray[np.float32]:
    vector = np.zeros(NDIM, dtype=np.float32)
    vector[: len(values)] = values
    return vector


def face(
    n: int,
    vector: NDArray[np.float32],
    *,
    source: int | None = None,
    suggested: uuid.UUID | None = None,
) -> Face:
    """Face `n`, from its own picture unless `source` says otherwise."""
    return Face(
        id=uuid.UUID(int=n),
        source_id=uuid.UUID(int=1000 + (n if source is None else source)),
        vector=vector,
        suggested=suggested,
    )


def ids(groups: list[Group]) -> list[list[int]]:
    return [[f.id.int for f in group.faces] for group in groups]


def test_nothing_gives_no_groups() -> None:
    assert lookalike_groups([]) == []


def test_lookalikes_share_a_group_and_a_stranger_stands_alone() -> None:
    faces = [
        face(1, unit(1, 0.02)),
        face(2, unit(1, 0.04)),
        face(3, unit(1, 0.06)),
        face(4, unit(0, 1)),
    ]

    assert ids(lookalike_groups(faces)) == [[1, 2, 3], [4]]


def test_two_faces_from_one_picture_are_never_in_one_group() -> None:
    same_picture = [face(1, unit(1), source=7), face(2, unit(1), source=7)]
    elsewhere = face(3, unit(1))

    groups = lookalike_groups([*same_picture, elsewhere])

    for group in groups:
        assert len({f.source_id for f in group.faces}) == len(group.faces)
    assert sorted(len(g.faces) for g in groups) == [1, 2]  # the third joins one of the two


def test_a_chain_of_lookalikes_does_not_make_one_group() -> None:
    # 1~2 and 2~3 are close, but 1 and 3 are not: the group must hold only faces alike one by one
    step = np.arccos(LIMIT) * 0.9
    faces = [
        face(1, unit(np.cos(0), np.sin(0))),
        face(2, unit(np.cos(step), np.sin(step))),
        face(3, unit(np.cos(2 * step), np.sin(2 * step))),
    ]

    groups = lookalike_groups(faces)

    for group in groups:
        for a in group.faces:
            for b in group.faces:
                assert float(a.vector @ b.vector) >= LIMIT - 1e-6
    assert len(groups) == 2


def test_faces_are_grouped_by_the_person_suggested_first() -> None:
    alice, bob = uuid.UUID(int=901), uuid.UUID(int=902)
    faces = [
        face(1, unit(1), suggested=alice),
        face(2, unit(1), suggested=bob),
        face(3, unit(1), suggested=alice),
        face(4, unit(1), suggested=None),
    ]

    groups = lookalike_groups(faces)

    assert {(g.suggested, tuple(f.id.int for f in g.faces)) for g in groups} == {
        (alice, (1, 3)),
        (bob, (2,)),
        (None, (4,)),
    }


def test_the_same_faces_give_the_same_groups_in_the_same_order() -> None:
    rng = random.Random(3)
    base = [face(n, unit(*[rng.gauss(0, 1) for _ in range(NDIM)])) for n in range(1, 60)]
    # near copies, so that there are groups to order
    base += [face(100 + n, f.vector + np.float32(0.01)) for n, f in enumerate(base[:20])]
    first = ids(lookalike_groups(base))

    shuffled = list(base)
    rng.shuffle(shuffled)

    assert ids(lookalike_groups(shuffled)) == first
    assert ids(lookalike_groups(base)) == first


def test_bigger_groups_come_first() -> None:
    faces = [face(1, unit(0, 1)), face(2, unit(1)), face(3, unit(1)), face(4, unit(1))]

    assert [len(g.faces) for g in lookalike_groups(faces)] == [3, 1]


def test_only_the_direction_of_a_vector_matters() -> None:
    faces = [face(1, unit(1)), face(2, unit(5)), face(3, unit(0.01))]

    assert ids(lookalike_groups(faces)) == [[1, 2, 3]]


def test_a_vector_that_is_not_finite_or_is_empty_is_refused() -> None:
    with pytest.raises(ValueError, match="vector"):
        lookalike_groups([face(1, unit(float("nan")))])
    with pytest.raises(ValueError, match="vector"):
        lookalike_groups([face(1, unit())])


def test_two_thousand_unplaced_faces_are_grouped_in_a_few_seconds() -> None:
    """B8: 2,000 synthetic 512-number vectors: 150 people, a few faces each, from 600 pictures."""
    rng = np.random.default_rng(7)
    people = rng.normal(size=(150, 512)).astype(np.float32)
    faces = []
    for n in range(2000):
        person = people[n % 150]
        vector = person + rng.normal(scale=0.02, size=512).astype(np.float32)
        faces.append(face(n + 1, vector, source=n % 600))

    started = time.perf_counter()
    groups = lookalike_groups(faces)
    seconds = time.perf_counter() - started

    print(f"B8: {len(faces)} faces -> {len(groups)} groups in {seconds:.2f} s")
    assert sum(len(g.faces) for g in groups) == 2000
    assert seconds < 10
