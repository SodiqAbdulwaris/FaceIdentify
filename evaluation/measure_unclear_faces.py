"""How recognition does on faces that are small or blurred, as people far from the camera are.

    PYTHONPATH=. uv run python evaluation/measure_unclear_faces.py \
        --dataset evaluation/datasets/lfw-pool --local-state-root local-models/state

The recorded evaluations use portraits: faces of about 100 pixels and more. Here each person gives
one photograph to remember and another to recognise, and both are also shrunk until the face is a
given number of pixels wide (or blurred), put on an empty picture of the detector's own size, and
found and read again by the installed models. Then the approved rule (threshold, margin) is applied
to every face twice: with its person among the remembered ones, and with that person taken out, when
any match is a stranger's. Totals only: no name, picture or per-person figure is printed or written.
Labels are the dataset's own. It changes nothing: no library, policy or threshold.
"""

import argparse
import uuid
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter

from backend.api.real import APPROVED_MATCHING
from backend.app.recognition.face_clarity import is_unclear
from backend.app.runtime.package_store import RuntimePackageStore
from backend.app.runtime.perception_client import PerceptionClient, supervisor_for
from backend.infrastructure.storage.layout import StorageRoots
from evaluation.measure_operating_point import DEVICES, POLICY, dominant, plan_from

SIDE = 640  # the detector's own input, so a shrunk face reaches it at the size it was shrunk to
# name -> (the face's shorter side in pixels or None: its own, the blur as a share of that side)
VERSIONS: dict[str, tuple[int | None, float]] = {
    "as it is": (None, 0),
    "50 px": (50, 0),
    "32 px": (32, 0),
    "16 px": (16, 0),
    "a little blurred": (None, 1 / 30),
    "blurred": (None, 1 / 20),
    "very blurred": (None, 1 / 12),
    "50 px, blurred": (50, 1 / 20),
    "32 px, blurred": (32, 1 / 20),
}


def version_of(image: Image.Image, box: Any, version: str) -> np.ndarray:
    pixels, blur = VERSIONS[version]
    shorter = min((box[2] - box[0]) * image.width, (box[3] - box[1]) * image.height)
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(shorter * blur))
    if pixels is not None:
        scale = min(1.0, pixels / shorter)
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        image = image.resize(size, Image.Resampling.LANCZOS)
    if max(image.size) < SIDE:
        canvas = Image.new("RGB", (SIDE, SIDE), (114, 114, 114))
        canvas.paste(image, ((SIDE - image.width) // 2, (SIDE - image.height) // 2))
        image = canvas
    return np.asarray(image, dtype=np.uint8)


def outcome(scores: np.ndarray, own: int | None, threshold: float, margin: float) -> str:
    """`scores`: a face against each remembered person (-1: not remembered)."""
    best, second = np.partition(scores, -2)[[-1, -2]]
    if best < threshold or (second > -1 and best - second < margin):
        return "waits"
    return "right" if own is not None and int(np.argmax(scores)) == own else "wrong"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--local-state-root", type=Path, required=True)
    parser.add_argument("--provider", default="DmlExecutionProvider", choices=sorted(DEVICES))
    parser.add_argument("--people", type=int, default=400)
    arguments = parser.parse_args()
    (numbers,) = APPROVED_MATCHING.values()
    threshold, margin = numbers["match_threshold"], numbers["margin"]
    folders = [d for d in sorted(arguments.dataset.iterdir()) if d.is_dir()]
    pairs = [p for p in (sorted(d.glob("*.jpg"))[:2] for d in folders) if len(p) == 2]
    pairs = pairs[: arguments.people]
    roots = StorageRoots(Path(), arguments.local_state_root)
    plan, _ = plan_from(RuntimePackageStore(roots, new_id=uuid.uuid4), arguments.provider)
    supervisor = supervisor_for(plan, POLICY)
    client = PerceptionClient(supervisor, plan, new_id=uuid.uuid4)
    # [which photograph][version] -> a vector for each person, or None; and whether it was unclear
    vectors: list[dict[Any, list[Any]]] = [{v: [] for v in VERSIONS} for _ in range(2)]
    unclear: list[dict[Any, list[Any]]] = [{v: [] for v in VERSIONS} for _ in range(2)]
    try:
        for pair in pairs:
            for which, path in enumerate(pair):
                image = Image.open(path).convert("RGB")
                subject = dominant(client.detect(np.asarray(image, dtype=np.uint8)).detections)
                for version in VERSIONS:
                    vector, doubtful = None, None
                    if subject is not None:
                        pixels = version_of(image, subject.box, version)
                        found = dominant(client.detect(pixels).detections)
                        if found is not None:
                            vector = client.represent(pixels, (found,)).vectors[0].vector
                            high, wide = pixels.shape[:2]  # (boxes and points are fractions)
                            x1, y1, x2, y2 = found.box
                            doubtful = is_unclear(
                                ((x2 - x1) * wide, (y2 - y1) * high),
                                found.score,
                                [(x * wide, y * high) for x, y in found.landmarks],
                            )
                    vectors[which][version].append(vector)
                    unclear[which][version].append(doubtful)
    finally:
        supervisor.stop()

    print(f"{len(pairs)} people; a match needs {threshold} and a lead of {margin}")
    print(
        "remembered | new face | found | called unclear"
        " | recognised | as someone else | strangers matched"
    )
    for remembered, asked in [("as it is", v) for v in VERSIONS] + [(v, v) for v in VERSIONS][1:]:
        gallery = vectors[0][remembered]
        known = np.array([v is not None for v in gallery])
        matrix = np.stack([v if v is not None else np.zeros(512, np.float32) for v in gallery])
        faces = [(i, v) for i, v in enumerate(vectors[1][asked]) if v is not None and known[i]]
        results: list[tuple[str, str]] = []
        for person, vector in faces:
            scores = np.where(known, matrix @ vector, -1.0)
            with_them = outcome(scores, person, threshold, margin)
            scores[person] = -1.0
            results.append((with_them, outcome(scores, None, threshold, margin)))
        total = max(1, len(results))
        called_unclear = sum(bool(unclear[1][asked][i]) for i, _ in faces)

        def share(count: int, of: int = total) -> str:
            return f"{count} ({count / of:.1%})"

        print(
            f"{remembered} | {asked} | {share(len(faces), len(pairs))} | {share(called_unclear)}"
            f" | {share(sum(a == 'right' for a, _ in results))}"
            f" | {share(sum(a == 'wrong' for a, _ in results))}"
            f" | {share(sum(b == 'wrong' for _, b in results))}"
        )


if __name__ == "__main__":
    main()
