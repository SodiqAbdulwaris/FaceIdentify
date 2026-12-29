"""How often the lookalike grouping rule mixes two people or splits one (Faces to name, B7).

Reads the stored face vectors of the public evaluation sets in place (LFW, CelebA, the Commons
sets) and prints totals only: for each limit, how many groups held two or more people, how many
faces would be wrongly named if someone named each group wholesale after its most common person,
and how many people were split over two or more groups. No picture, name or per-person figure is
printed or written. Every vector is treated as a face from its own picture, with no suggested
person, which is the hardest case for the rule: a suggestion only separates faces further.

    uv run python -m evaluation.measure_lookalike_groups --datasets <evaluation/datasets>
"""

import argparse
import uuid
from collections import Counter
from pathlib import Path

import numpy as np

from backend.app.recognition.lookalike_groups import Face, lookalike_groups

LIMITS = (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70)
SETS = {
    "LFW": "lfw/embeddings-6c8808d2fac7-f069c3e4b619209d-subject.npz",
    "CelebA": "celeba/embeddings-6c8808d2fac7-e25eae6d3264e232-subject.npz",
    "Commons (celebrities)": "celebs-commons/embeddings-6c8808d2fac7-93f67c871bf06e23-subject.npz",
    "Commons (public domain)": "commons-pd/embeddings-6c8808d2fac7-subject.npz",
}


def load(path: Path) -> tuple[list[Face], list[str]]:
    faces: list[Face] = []
    people: list[str] = []
    with np.load(path, allow_pickle=False) as archive:
        for key in sorted(archive.files):
            n = len(faces) + 1
            faces.append(Face(uuid.UUID(int=n), uuid.UUID(int=n), archive[key], None))
            people.append(key.split("|")[0])
    return faces, people


def measure(
    faces: list[Face], people: list[str], limit: float
) -> tuple[int, int, int, int, int, int]:
    """(groups, mixed groups, faces in them that are not their group's commonest person,
    people split over several groups, people, faces left alone)"""
    person = {face.id: people[face.id.int - 1] for face in faces}
    groups = lookalike_groups(faces, limit)
    mixed = wrong = 0
    where: dict[str, set[int]] = {}
    for number, group in enumerate(groups):
        names = Counter(person[f.id] for f in group.faces)
        for name in names:
            where.setdefault(name, set()).add(number)
        if len(names) > 1:
            mixed += 1
            wrong += len(group.faces) - max(names.values())
    split = sum(1 for numbers in where.values() if len(numbers) > 1)
    alone = sum(1 for g in groups if len(g.faces) == 1)
    return len(groups), mixed, wrong, split, len(where), alone


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", type=Path, required=True)
    root = parser.parse_args().datasets
    loaded = {name: load(root / relative) for name, relative in SETS.items()}
    # Together, a name that two sets share is one person (the same celebrity in LFW and Commons).
    joined_faces = [f for faces, _ in loaded.values() for f in faces]
    loaded["All four together"] = (
        [Face(uuid.UUID(int=n + 1), uuid.UUID(int=n + 1), f.vector, None)
         for n, f in enumerate(joined_faces)],
        [p for _, people in loaded.values() for p in people],
    )  # fmt: skip
    for name, (faces, people) in loaded.items():
        print(f"\n{name}: {len(faces)} faces, {len(set(people))} people")
        print("limit  groups  mixed groups  faces wrongly named  people split  faces alone")
        for limit in LIMITS:
            groups, mixed, wrong, split, total, alone = measure(faces, people, limit)
            print(
                f"{limit:5.2f}  {groups:6d}  {mixed:12d}  {wrong:19d}  "
                f"{split:5d} of {total:<4d}  {alone:6d}"
            )


if __name__ == "__main__":
    main()
