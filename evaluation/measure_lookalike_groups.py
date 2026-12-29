"""How often the lookalike grouping rule mixes two people or splits one (Faces to name, B7).

Reads the stored face vectors of the public evaluation sets in place (LFW, CelebA, the Commons
sets) and prints totals only: for each limit, how many groups held two or more people, how many
faces would be wrongly named if someone named each group wholesale after its most common person,
and how many people were split over two or more groups. No picture, name or per-person figure is
printed or written. Every vector is treated as a face from its own picture, with no suggested
person. Then the same faces are grouped again as the screen does it, each carrying a stored
suggestion that is noise (a weak, different candidate per face; or a clear, random one per face).
The grouping takes no suggestion, so its totals are those of the run without by construction; the
lines say how many groups were offered a person, which should be none (or a few, by chance).

    uv run python -m evaluation.measure_lookalike_groups --datasets <evaluation/datasets>
"""

import argparse
import uuid
from collections import Counter
from pathlib import Path

import numpy as np

from backend.app.recognition.lookalike_groups import (
    Face,
    Hint,
    group_suggestion,
    lookalike_groups,
)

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
            faces.append(Face(uuid.UUID(int=n), uuid.UUID(int=n), archive[key]))
            people.append(key.split("|")[0])
    return faces, people


def groups_of(faces: list[Face], limit: float) -> list[list[Face]]:
    """The groups the screen draws: likeness only (a suggestion is worked out afterwards)."""
    return lookalike_groups(faces, limit)


def noisy_hints(faces: list[Face], kind: str) -> dict[uuid.UUID, list[Hint]]:
    """A stored suggestion per face that means nothing: `weak` ones the policy does not call a
    match, or `clear` ones for a random person out of thirty."""
    rng = np.random.default_rng(11)
    pool = [uuid.UUID(int=10**6 + n) for n in range(500)]
    out: dict[uuid.UUID, list[Hint]] = {}
    for face in faces:
        if kind == "weak":
            who = rng.choice(len(pool), size=3, replace=False)
            scores = sorted(rng.uniform(0.05, 0.44, size=3), reverse=True)
            out[face.id] = [Hint(pool[i], float(x)) for i, x in zip(who, scores, strict=True)]
        else:
            first, second = rng.choice(30, size=2, replace=False)
            out[face.id] = [Hint(pool[first], 0.60), Hint(pool[second], 0.20)]
    return out


def offered(groups: list[list[Face]], hints: dict[uuid.UUID, list[Hint]]) -> int:
    return sum(
        1
        for group in groups
        if group_suggestion([hints[f.id] for f in group], match_threshold=0.45, margin=0.10)
    )


def measure(
    faces: list[Face], people: list[str], limit: float
) -> tuple[int, int, int, int, int, int]:
    """(groups, mixed groups, faces in them that are not their group's commonest person,
    people split over several groups, people, faces left alone)"""
    person = {face.id: people[face.id.int - 1] for face in faces}
    groups = groups_of(faces, limit)
    mixed = wrong = 0
    where: dict[str, set[int]] = {}
    for number, group in enumerate(groups):
        names = Counter(person[f.id] for f in group)
        for name in names:
            where.setdefault(name, set()).add(number)
        if len(names) > 1:
            mixed += 1
            wrong += len(group) - max(names.values())
    split = sum(1 for numbers in where.values() if len(numbers) > 1)
    alone = sum(1 for g in groups if len(g) == 1)
    return len(groups), mixed, wrong, split, len(where), alone


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", type=Path, required=True)
    root = parser.parse_args().datasets
    loaded = {name: load(root / relative) for name, relative in SETS.items()}
    # Together, a name that two sets share is one person (the same celebrity in LFW and Commons).
    joined_faces = [f for faces, _ in loaded.values() for f in faces]
    loaded["All four together"] = (
        [Face(uuid.UUID(int=n + 1), uuid.UUID(int=n + 1), f.vector)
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
        print("with a noisy stored suggestion on every face (groups are the same: see above):")
        print("limit  groups offered a person: weak suggestions / clear but random ones")
        for limit in LIMITS:
            groups = groups_of(faces, limit)  # (the screen groups before it reads any hint)
            weak, clear = (offered(groups, noisy_hints(faces, k)) for k in ("weak", "clear"))
            print(f"{limit:5.2f}  {weak:6d} / {clear}   of {len(groups)}")


if __name__ == "__main__":
    main()
