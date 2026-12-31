"""Which faces are too small, too turned or too doubtful to be recognised."""

import pytest

from backend.app.recognition.face_clarity import is_unclear

FRONT = [(40.0, 40.0), (80.0, 40.0), (60.0, 60.0), (45.0, 80.0), (75.0, 80.0)]


def turned(nose_x: float) -> list[tuple[float, float]]:
    return [*FRONT[:2], (nose_x, 60.0), *FRONT[3:]]


@pytest.mark.parametrize(
    ("box", "score", "points", "unclear"),
    [
        ((120, 160), 0.9, FRONT, False),
        ((49, 160), 0.9, FRONT, True),  # small
        ((160, 49), 0.9, FRONT, True),
        ((120, 160), 0.69, FRONT, True),  # doubtful
        ((120, 160), 0.9, turned(79), False),  # the nose under an eye is the limit
        ((120, 160), 0.9, turned(81), True),
        ((120, 160), 0.9, turned(39), True),  # to the other side
        ((120, 160), 0.9, [(40.0, 40.0)] * 5, True),  # exactly from the side
        ((120, 160), None, None, False),  # what is not known is not held against it
    ],
)
def test_a_face_is_unclear_past_any_limit(
    box: tuple[float, float],
    score: float | None,
    points: list[tuple[float, float]] | None,
    unclear: bool,
) -> None:
    assert is_unclear(box, score, points) is unclear


def test_a_tilted_head_is_not_a_turned_one() -> None:
    tilted = [(y, x) for x, y in FRONT]
    assert is_unclear((120, 160), 0.9, tilted) is False
