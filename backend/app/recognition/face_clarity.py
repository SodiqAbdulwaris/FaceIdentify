"""Whether a face is too small, too turned or too doubtful to be recognised (Faces to name).

It only sorts the screen: an unclear face is still kept, searched and nameable. The limits come from
404 faces of 80 of the owner's photographs (2026-12-31): a face past any of them resembled a face in
another picture about 20% of the time, a clear one 80% to 95%. They are for sorting, not for
matching, which has its own approved policy.
"""

from collections.abc import Sequence

SMALLEST_PX = 50  # the shorter side of the face's box, in the picture's own pixels
LOWEST_SCORE = 0.70  # how sure the detector was that this is a face
MOST_TURNED = 0.50  # how far the nose is from the middle of the eyes, in eye distances


def is_unclear(
    box_px: tuple[float, float],
    detection_score: float | None,
    landmarks_px: Sequence[tuple[float, float]] | None,
) -> bool:
    """`landmarks_px`: left eye, right eye, nose, then the mouth. What is not known is not held
    against the face."""
    if min(box_px) < SMALLEST_PX:
        return True
    if detection_score is not None and detection_score < LOWEST_SCORE:
        return True
    if landmarks_px is None:
        return False
    (left_x, left_y), (right_x, right_y), (nose_x, nose_y) = landmarks_px[:3]
    across, down = right_x - left_x, right_y - left_y
    apart = across * across + down * down
    if apart == 0:
        return True  # (both eyes in one place: seen exactly from the side)
    # The nose's place along the line between the eyes: 0 is the middle, 0.5 is under an eye.
    along = (nose_x - (left_x + right_x) / 2) * across + (nose_y - (left_y + right_y) / 2) * down
    return abs(along) / apart > MOST_TURNED
