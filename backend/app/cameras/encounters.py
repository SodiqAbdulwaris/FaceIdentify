"""Encounters: who was in front of a camera, from when to when (M7 step 4; plan C3, C8).

Each sampled frame's detections go through M6's NumPy tracker (`tracking.Tracker`); a track is
an encounter. Time is cut into slots of `1 / fps` seconds of the session's monotonic clock, so a
dropped frame is a skipped slot, and a track not seen for `gap_seconds` ends: its encounter
closes. A `Gap` in the stream (the camera broke) closes every encounter and starts a new tracker,
so nothing is continued across unobserved time.

A face that moves fast between two samples does not overlap where it was, so the tracker starts a
new track for it. When a face has just appeared while someone who was in view a moment ago (within
the gap) is not in this frame, `see` asks the caller how alike the two faces are (`alike`) and
carries the most alike visit on if they reach `SAME_VISIT`, instead of starting a second. Position
never decides that: two people passing one after the other stay two visits, and two faces ever seen
in one frame are two people, however alike.

Memory is not every frame (identity model: "not every frame is a learning event"). While an
encounter is open it keeps only a small pool of its best sightings, each as a **face crop**
(the box widened by `CROP_MARGIN` on every side, so alignment has the whole face) with the
detection redrawn in the crop's own coordinates; the frame itself is never kept. When it
closes, M6's selection (`select_kept`) picks at most `keep` of them, spread over the encounter, to
be embedded and recorded. Nothing here touches the worker or the database.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from backend.app.processing.tracking import Candidate, Tracker, select_kept
from backend.ml.contracts.messages import Detection

CROP_MARGIN = 0.5  # of the box's width and height, on each side
MIN_IOU = 0.2  # as for videos
# A new visit is compared with the ones just out of view in its first frames only (the first may be
# blurred by the movement that lost the track), so the cost of comparing is bounded.
JOIN_FRAMES = 3
# Two faces at least this alike (cosine) are one person who moved. Lower than the policy's match
# threshold on purpose: the movement that loses a track blurs the face (on a real camera one person
# scored 0.28 to 0.42 against themselves), and this is no identity decision. It asks whether whoever
# was here a moment ago is still here, and 99 in 100 pairs of different people score under 0.164 and
# 999 in 1,000 under 0.326 (docs/research/measured-operating-point.md).
SAME_VISIT = 0.25
# Under the policy's own threshold the answer may be wrong, so the best face of each part of the
# visit is then recorded: the frozen policy names a visit only if all its faces agree, and a second
# person joined by mistake leaves it unnamed instead of lending the first one their time.
SURE_VISIT = 0.45


@dataclass(frozen=True, slots=True)
class Sighting:
    """One face as kept: its crop, and the detection in the crop's coordinates."""

    sequence: int  # the frame's number in the stream (for display, like a video's frame index)
    at_ms: int  # UTC wall-clock milliseconds when the frame arrived
    crop: NDArray[np.uint8]
    detection: Detection
    detector: Any  # the detector variant that ran (`PlannedVariant`), for provenance


@dataclass(slots=True)
class Encounter:
    track: int
    start_ms: int
    end_ms: int
    start_sequence: int
    end_sequence: int
    pool: list[Candidate] = field(default_factory=list)  # each `key` is a `Sighting`
    frames: int = 0  # how many frames showed it
    apart: set[int] = field(default_factory=set)  # tracks seen in one frame with it: other people
    parts: list[list[Candidate]] = field(default_factory=list)  # the pools of earlier, unsure parts

    @property
    def best(self) -> Sighting:
        sighting: Sighting = max(self.pool, key=lambda c: c.merit).key
        return sighting

    def chosen(self, *, keep: int, min_score: float) -> list[Sighting]:
        """At most `keep` sightings to record, spread over the encounter, in time order."""
        kept = [c for part in self.parts for c in select_kept(part, keep=1, min_score=min_score)]
        room = max(0, keep - len(kept))
        kept += select_kept(self.pool, keep=room, min_score=min_score)
        return [candidate.key for candidate in sorted(kept, key=lambda c: c.slot)]


def crop_face(
    pixels: NDArray[np.uint8], detection: Detection
) -> tuple[NDArray[np.uint8], Detection]:
    """The face with a margin, and its detection redrawn in the crop's coordinates (0 to 1)."""
    height, width = pixels.shape[:2]
    x0, y0, x1, y1 = detection.box
    mx, my = (x1 - x0) * CROP_MARGIN, (y1 - y0) * CROP_MARGIN
    # (pixel edges rounded first, so float noise such as 140.00000000000003 is not a pixel more)
    left = max(0, math.floor(round((x0 - mx) * width, 6)))
    top = max(0, math.floor(round((y0 - my) * height, 6)))
    right = min(width, max(left + 1, math.ceil(round((x1 + mx) * width, 6))))
    bottom = min(height, max(top + 1, math.ceil(round((y1 + my) * height, 6))))
    crop = np.ascontiguousarray(pixels[top:bottom, left:right])
    cw, ch = right - left, bottom - top

    def inside(x: float, y: float) -> tuple[float, float]:
        return (
            min(1.0, max(0.0, (x * width - left) / cw)),
            min(1.0, max(0.0, (y * height - top) / ch)),
        )

    (bx0, by0), (bx1, by1) = inside(x0, y0), inside(x1, y1)
    landmarks = (
        None if detection.landmarks is None else tuple(inside(x, y) for x, y in detection.landmarks)
    )
    return crop, Detection(0, 0, (bx0, by0, bx1, by1), detection.score, landmarks)


class Encounters:
    def __init__(self, *, fps: float, gap_seconds: float, pool: int = 8, keep: int = 3) -> None:
        """`keep`: how many faces of a visit will be recorded (`Encounter.chosen`)."""
        if not (fps > 0 and gap_seconds > 0 and pool >= 1):
            raise ValueError("the rate, the gap and the pool must be positive")
        self._fps = fps
        self._gap_slots = max(1, math.ceil(gap_seconds * fps))
        self._pool = pool
        self._keep = keep
        self._tracker = Tracker(min_iou=MIN_IOU, max_gap=self._gap_slots)
        self._open: dict[int, Encounter] = {}

    @property
    def open(self) -> int:
        return len(self._open)

    def see(
        self,
        *,
        elapsed: float,
        sequence: int,
        at_ms: int,
        pixels: NDArray[np.uint8],
        detections: Sequence[Detection],
        detector: Any = None,
        alike: Callable[[Sighting, Sighting], float] = lambda _before, _now: 0.0,
    ) -> list[Encounter]:
        """Add one frame's faces (`elapsed`: monotonic seconds since the session began). Returns
        the encounters this frame closed: those whose track ended. `alike`: the cosine of two
        sightings' faces (asked only as the module docstring says)."""
        slot = math.floor(elapsed * self._fps)
        tracks = self._tracker.update(
            slot, [d.box for d in detections], [d.landmarks for d in detections]
        )
        for detection, track in zip(detections, tracks, strict=True):
            encounter = self._open.setdefault(
                track, Encounter(track, at_ms, at_ms, sequence, sequence)
            )
            encounter.end_ms, encounter.end_sequence = at_ms, sequence
            encounter.frames += 1
            encounter.apart.update(other for other in tracks if other != track)
            candidate = Candidate(
                track, detection.score, detection.box, None, detection.landmarks, slot
            )
            worst = min(encounter.pool, key=lambda c: c.merit, default=None)
            if len(encounter.pool) >= self._pool:
                assert worst is not None
                if candidate.merit <= worst.merit:
                    continue
                encounter.pool.remove(worst)
            crop, inner = crop_face(pixels, detection)
            encounter.pool.append(
                Candidate(
                    track,
                    detection.score,
                    detection.box,
                    Sighting(sequence, at_ms, crop, inner, detector),
                    detection.landmarks,
                    slot,
                )
            )
        self._join(tracks, alike)
        live = {track[0] for track in self._tracker.state()["live"]}
        for encounter in self._open.values():
            encounter.apart &= live  # (a track that ended is never compared again)
        # (the tracker forgets a track at its next update after the gap: an empty frame ends it)
        ended = [track for track in self._open if track not in live]
        return [self._open.pop(track) for track in ended]

    def _join(self, seen: Sequence[int], alike: Callable[[Sighting, Sighting], float]) -> None:
        """Carry on a visit whose face moved out from under its track (see the module docstring)."""
        for new in seen:
            now = self._open[new]
            if now.frames > JOIN_FRAMES:
                continue
            live = {track[0] for track in self._tracker.state()["live"]}
            away = [
                encounter
                for track, encounter in self._open.items()
                if track in live and track not in seen and track not in now.apart
            ]
            scores = [(alike(before.best, now.best), before.end_ms, before) for before in away]
            score, _, before = max(scores, key=lambda s: s[:2], default=(0.0, 0, now))
            if score < SAME_VISIT:
                continue
            parts = [*before.parts, *now.parts]
            pool = now.pool
            if score < SURE_VISIT:
                parts.append(before.pool)
            else:
                pool = sorted([*before.pool, *now.pool], key=lambda c: -c.merit)[: self._pool]
            if len(parts) + 1 > self._keep:  # (no room to record a face of every part and this one)
                continue
            # the visit goes on under the track now in view, from whichever began first
            first = min(before, now, key=lambda e: e.start_ms)
            now.start_ms, now.start_sequence = first.start_ms, first.start_sequence
            now.frames += before.frames
            now.apart |= before.apart
            for encounter in self._open.values():
                if before.track in encounter.apart:
                    encounter.apart.add(new)
            now.pool = [replace(candidate, track=new) for candidate in pool]
            now.parts = [[replace(c, track=new) for c in part] for part in parts]
            del self._open[before.track]
            self._tracker.forget(before.track)

    def close_all(self) -> list[Encounter]:
        """Every open encounter (the stream broke or the session ends); tracking starts afresh."""
        closed = list(self._open.values())
        self._open.clear()
        self._tracker = Tracker(min_iou=MIN_IOU, max_gap=self._gap_slots)
        return closed
