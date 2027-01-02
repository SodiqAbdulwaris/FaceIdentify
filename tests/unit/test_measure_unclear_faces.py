"""The rule and the shrinking behind `evaluation/measure_unclear_faces.py`."""

import numpy as np
import pytest
from PIL import Image

from evaluation.measure_unclear_faces import SIDE, outcome, version_of


@pytest.mark.parametrize(
    ("scores", "own", "expected"),
    [
        ([0.8, 0.1, -1.0], 0, "right"),
        ([0.8, 0.1, -1.0], 1, "wrong"),
        ([0.8, 0.1, -1.0], None, "wrong"),  # a stranger who is matched at all
        ([0.44, 0.1, -1.0], 0, "waits"),
        ([0.8, 0.75, -1.0], 0, "waits"),  # no lead over the next person
        ([0.5, -1.0, -1.0], 0, "right"),  # nobody else is remembered
    ],
)
def test_the_rule_is_the_one_processing_uses(
    scores: list[float], own: int | None, expected: str
) -> None:
    assert outcome(np.array(scores), own, 0.45, 0.10) == expected


def test_a_face_is_shrunk_to_the_size_asked_for_and_keeps_its_place_in_the_middle() -> None:
    image = Image.new("RGB", (200, 200), (255, 255, 255))

    pixels = version_of(image, (0.25, 0.25, 0.75, 0.75), "50 px")  # (a face of 100 pixels)

    white = np.argwhere((pixels == 255).all(axis=2))
    assert pixels.shape == (SIDE, SIDE, 3)
    assert (white.min(axis=0).tolist(), white.max(axis=0).tolist()) == ([270, 270], [369, 369])
