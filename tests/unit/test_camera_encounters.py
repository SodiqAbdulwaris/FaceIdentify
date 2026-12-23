"""Encounters from tracked faces, without the worker or the database (M7 step 4; plan C3, C8)."""

import itertools
from collections.abc import Callable

import numpy as np
import pytest

from backend.app.cameras.encounters import Encounters, Sighting, crop_face
from backend.ml.contracts.messages import Detection

PIXELS = np.arange(100 * 200 * 3, dtype=np.uint32).astype(np.uint8).reshape(100, 200, 3)


def face(x0: float, score: float = 0.9) -> Detection:
    return Detection(0, 0, (x0, 0.2, x0 + 0.2, 0.6), score, ((x0 + 0.05, 0.3), (x0 + 0.15, 0.3)))


def test_a_crop_has_a_margin_and_the_detection_in_its_own_coordinates() -> None:
    crop, inner = crop_face(PIXELS, face(0.4))

    assert crop.shape == (80, 80, 3)  # 40 x 40 px box, 20 px more each side (rows clipped at 0)
    assert inner.box == pytest.approx((0.25, 0.0 + 20 / 80, 0.75, 60 / 80))
    assert inner.landmarks is not None
    assert [v for point in inner.landmarks for v in point] == pytest.approx(
        [0.375, 30 / 80, 0.625, 30 / 80]
    )
    assert (inner.score, inner.detection_index) == (0.9, 0)


def test_a_crop_at_the_edge_is_clipped_to_the_picture() -> None:
    crop, inner = crop_face(PIXELS, Detection(0, 0, (0.0, 0.0, 0.1, 0.1), 0.5, None))

    assert crop.shape == (15, 30, 3)
    assert inner.box == pytest.approx((0.0, 0.0, 20 / 30, 10 / 15))
    assert inner.landmarks is None


def test_an_encounter_closes_after_the_gap_and_keeps_its_best_sightings() -> None:
    encounters = Encounters(fps=5, gap_seconds=1, pool=2)
    scores = [0.6, 0.9, 0.5, 0.95]
    for n, score in enumerate(scores):
        assert encounters.see(
            elapsed=n / 5, sequence=n + 1, at_ms=1000 + 200 * n, pixels=PIXELS,
            detections=[face(0.4, score)],
        ) == []  # fmt: skip
    assert encounters.open == 1
    closed: list[object] = []
    for n in range(4, 11):  # a second and more without the face
        closed += encounters.see(
            elapsed=n / 5, sequence=n + 1, at_ms=1000 + 200 * n, pixels=PIXELS, detections=[]
        )

    (encounter,) = closed
    assert (encounter.start_ms, encounter.end_ms) == (1000, 1600)  # type: ignore[attr-defined]
    assert sorted(c.score for c in encounter.pool) == [0.9, 0.95]  # type: ignore[attr-defined]
    chosen = encounter.chosen(keep=3, min_score=0.5)  # type: ignore[attr-defined]
    assert [s.sequence for s in chosen] == [2, 4]  # in time order
    assert encounters.open == 0


def test_close_all_ends_every_encounter_and_starts_tracking_afresh() -> None:
    encounters = Encounters(fps=5, gap_seconds=1)
    encounters.see(elapsed=0, sequence=1, at_ms=0, pixels=PIXELS, detections=[face(0.1), face(0.6)])

    assert len(encounters.close_all()) == 2
    assert encounters.close_all() == []
    encounters.see(elapsed=0.2, sequence=2, at_ms=200, pixels=PIXELS, detections=[face(0.1)])
    assert [e.track for e in encounters.close_all()] == [0]  # a new tracker counts from zero


@pytest.mark.parametrize(("fps", "gap", "pool"), [(0, 1, 1), (5, 0, 1), (5, 1, 0)])
def test_the_rate_the_gap_and_the_pool_must_be_positive(fps: float, gap: float, pool: int) -> None:
    with pytest.raises(ValueError, match="positive"):
        Encounters(fps=fps, gap_seconds=gap, pool=pool)


def walk(encounters: Encounters, *xs: float | None, alike: float) -> list[object]:
    """A face at each x in turn (None: nobody in the frame), 5 frames a second."""
    closed: list[object] = []
    for n, x in enumerate(xs):
        closed += encounters.see(
            elapsed=n / 5, sequence=n + 1, at_ms=200 * n, pixels=PIXELS,
            detections=[] if x is None else [face(x)], alike=lambda _before, _now: alike,
        )  # fmt: skip
    return closed


def test_a_face_that_jumps_across_the_picture_is_still_one_visit() -> None:
    encounters = Encounters(fps=5, gap_seconds=1)

    assert walk(encounters, 0.0, 0.7, 0.1, 0.7, alike=0.5) == []  # nowhere overlapping
    assert encounters.open == 1

    (visit,) = encounters.close_all()
    assert (visit.start_ms, visit.end_ms, visit.start_sequence, visit.frames) == (0, 600, 1, 4)
    assert len({c.track for c in visit.pool}) == 1
    assert [s.sequence for s in visit.chosen(keep=3, min_score=0.5)] != []


def test_someone_else_right_after_is_another_visit() -> None:
    encounters = Encounters(fps=5, gap_seconds=1)

    walk(encounters, 0.0, 0.7, alike=0.2)

    assert encounters.open == 2


def scene(
    encounters: Encounters, *frames: tuple[float, ...], alike: Callable[[Sighting, Sighting], float]
) -> None:
    for n, xs in enumerate(frames):
        encounters.see(elapsed=n / 5, sequence=n + 1, at_ms=200 * n, pixels=PIXELS,
                       detections=[face(x) for x in xs], alike=alike)  # fmt: skip


def test_a_new_face_is_compared_in_its_first_frames_only() -> None:
    asked: list[tuple[int, int]] = []

    def alike(before: Sighting, now: Sighting) -> float:
        asked.append((before.sequence, now.sequence))
        return 0.0

    scene(Encounters(fps=5, gap_seconds=2), (0.0,), *[(0.7,)] * 6, alike=alike)

    assert len(asked) == 3


def test_two_people_seen_together_are_never_joined_however_alike() -> None:
    encounters = Encounters(fps=5, gap_seconds=2)

    scene(encounters, (0.0, 0.7), (0.7,), (0.7,), alike=lambda _before, _now: 1.0)

    assert encounters.open == 2


def test_who_was_seen_together_is_remembered_when_a_visit_is_carried_on() -> None:
    encounters = Encounters(fps=5, gap_seconds=2)
    # two people; one jumps to the middle and is joined; the other, back in view, is still not them
    scene(encounters, (0.0, 0.75), (0.4,), (0.75,), alike=lambda _before, _now: 1.0)

    assert encounters.open == 2


def test_the_most_alike_visit_is_the_one_carried_on() -> None:
    encounters = Encounters(fps=5, gap_seconds=2)
    scores = {1: 0.9, 2: 0.5}  # by the frame the earlier face was seen in

    def alike(before: Sighting, now: Sighting) -> float:
        return scores.get(before.sequence, 0.0) if now.sequence == 3 else 0.0

    scene(encounters, (0.0,), (0.75,), (0.4,), alike=alike)

    starts = sorted(e.start_ms for e in encounters.close_all())
    assert starts == [0, 200]  # the first one went on; the second stays on its own


def test_a_joined_visit_starts_when_the_first_of_the_two_did() -> None:
    encounters = Encounters(fps=5, gap_seconds=2)

    def alike(before: Sighting, _now: Sighting) -> float:
        return 1.0 if before.sequence == 2 else 0.0  # (asked once the older one is back)

    scene(encounters, (0.0,), (0.7,), (0.0,), alike=alike)  # the older track comes back

    (visit,) = encounters.close_all()
    assert (visit.start_ms, visit.start_sequence, visit.end_ms) == (0, 1, 400)


def test_blurred_faces_join_and_a_face_of_every_part_is_recorded() -> None:
    encounters = Encounters(fps=5, gap_seconds=2)
    for n, (x, score) in enumerate([(0.0, 0.95), (0.01, 0.95), (0.02, 0.95), (0.7, 0.6)]):
        encounters.see(elapsed=n / 5, sequence=n + 1, at_ms=200 * n, pixels=PIXELS,
                       detections=[face(x, score)], alike=lambda _b, _n: 0.28)  # fmt: skip

    (visit,) = encounters.close_all()

    chosen = [s.sequence for s in visit.chosen(keep=3, min_score=0.5)]
    assert 4 in chosen  # the weak one is not crowded out by the better faces before it
    assert min(chosen) < 4


def test_an_unsure_join_is_refused_when_a_part_would_go_unrecorded() -> None:
    encounters = Encounters(fps=5, gap_seconds=2)

    walk(encounters, 0.0, 0.7, 0.1, 0.75, alike=0.3)

    assert encounters.open == 2  # three parts in one visit, and the fourth begins another
    assert max(len(v.chosen(keep=3, min_score=0.5)) for v in encounters.close_all()) == 3


def test_whatever_the_joins_a_face_of_every_part_is_recorded() -> None:
    """Every order of refused, doubtful and sure answers over a face that jumps, then stays."""
    small = np.zeros((20, 40, 3), dtype=np.uint8)
    for answers in itertools.product((0.0, 0.3, 0.9), repeat=6):
        encounters, given = Encounters(fps=5, gap_seconds=9), list(answers)

        def alike(_before: Sighting, _now: Sighting, given: list[float] = given) -> float:
            return given.pop(0) if given else 0.0

        for n, x in enumerate((0.0, 0.25, 0.5, 0.75, 0.0, 0.0)):
            encounters.see(
                elapsed=n / 5,
                sequence=n + 1,
                at_ms=n,
                pixels=small,
                detections=[face(x)],
                alike=alike,
            )
        for visit in encounters.close_all():
            chosen = {s.sequence for s in visit.chosen(keep=3, min_score=0.5)}
            assert len(chosen) <= 3
            for part in (*visit.parts, visit.pool):
                assert chosen & {candidate.key.sequence for candidate in part}, answers


def test_the_face_of_a_part_is_chosen_by_the_same_quality_rule() -> None:
    encounters = Encounters(fps=5, gap_seconds=2)

    def see(n: int, detection: Detection) -> None:
        encounters.see(elapsed=n / 5, sequence=n + 1, at_ms=200 * n, pixels=PIXELS,
                       detections=[detection], alike=lambda _b, _n: 0.3)  # fmt: skip

    see(0, Detection(0, 0, (0.0, 0.1, 0.4, 0.9), 0.49, None))  # larger, but under the floor
    see(1, Detection(0, 0, (0.05, 0.2, 0.35, 0.8), 0.65, None))
    see(2, face(0.7))

    (visit,) = encounters.close_all()
    assert [s.sequence for s in visit.chosen(keep=3, min_score=0.5)] == [2, 3]


def test_a_joined_visit_keeps_no_more_than_its_pool() -> None:
    encounters = Encounters(fps=5, gap_seconds=1, pool=2)

    walk(encounters, 0.0, 0.01, 0.7, 0.71, alike=1.0)

    (visit,) = encounters.close_all()
    assert len(visit.pool) == 2
