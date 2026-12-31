"""Faces to name: every unplaced face of the visible pictures and videos, in groups of lookalikes,
and many of them named in one all-or-nothing change.

A group is drawn from stored vectors each time it is asked for and is never saved: reading changes
nothing, and nobody is named until a person says so (the rule is in `lookalike_groups`). Naming
goes through `resolve_representation` for each face, so each keeps the history that naming it alone
leaves, and through `name_identity` for a new person's name. If any face has changed since it was
shown, nothing at all is saved.
"""

import uuid
from collections.abc import Sequence
from math import inf
from typing import Annotated, Literal, Self

import numpy as np
from fastapi import APIRouter, Depends, Query
from numpy.typing import NDArray
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.api.dependencies import Library, get_backend
from backend.api.errors import ApiError
from backend.api.real import APPROVED_MATCHING
from backend.api.routes.memory import (
    BoundingBox,
    PersonReference,
    face_picture,
    identity_not_found,
    person_references,
)
from backend.api.routes.people import Name, name_in_use, person_not_found
from backend.api.routes.sources import MediaReference
from backend.api.startup import Backend
from backend.app.identities.corrections import resolve_representation
from backend.app.identities.models import Identity, IdentityState
from backend.app.identities.use_cases import IdentityManagerError
from backend.app.memory.index_coordinator import decode_vector
from backend.app.memory.models import (
    Observation,
    ObservationState,
    Representation,
    RepresentationState,
)
from backend.app.people.models import Person, PersonState
from backend.app.people.use_cases import (
    NameInUseError,
    assign_identity_to_person,
    name_identity,
)
from backend.app.recognition.face_clarity import is_unclear
from backend.app.recognition.known_people import closest, likeness_to_people
from backend.app.recognition.lookalike_groups import (
    Face,
    Hint,
    clear_person,
    group_suggestion,
    lookalike_groups,
)
from backend.app.sources.models import Source, SourceKind, SourceState

router = APIRouter(tags=["faces-to-name"])

# The groups are worked out in memory from a matrix of every pair of faces: this many at a time.
MAX_FACES = 4000
NAME_AT_ONCE = 500
LISTED = (SourceKind.IMAGE, SourceKind.VIDEO)  # (a camera's faces are placed on its own screen)
# "Clearly resembles" is what automatic matching already needs: the owner-approved operating point.
MATCHING = APPROVED_MATCHING["buffalo-l-verified-match-v1"]


class Suggested(BaseModel):
    identity_id: str
    person: PersonReference | None


class FaceToName(BaseModel):
    representation_id: str
    source_id: str
    bounding_box: BoundingBox
    face_crop: MediaReference | None  # a video face's own picture
    # How close this face looked to the suggested person: a score, not a probability.
    similarity: float | None
    # Whether this face clearly resembles the group's suggested person: what the suggestion rests
    # on, so the screen can drop it when the faces still being named no longer carry it.
    clear: bool


class Lookalikes(BaseModel):
    id: str  # the first face's: a key for the screen, not something saved
    suggested: Suggested | None
    faces: list[FaceToName]


class FacesToName(BaseModel):
    total_faces: int  # every unplaced face of the visible pictures and videos, less the ignored
    grouped_faces: int  # the ones the groups were made from (at most MAX_FACES)
    unclear_faces: int  # of those, the ones in groups too unclear to recognise
    ignored_faces: int  # put aside by the user: in none of the other numbers
    total_groups: int  # of the kind asked for
    groups: list[Lookalikes]  # this page of them


def _unclear(seen: Observation, source: Source) -> bool:
    """(a missing size, score or point is not held against the face)"""
    wide, high = source.width or 0, source.height or 0
    points = (seen.landmarks_json or {}).get("points")
    return is_unclear(
        (seen.bbox_width * wide, seen.bbox_height * high) if wide and high else (inf, inf),
        (seen.quality_json or {}).get("detection_score"),
        [(x * wide, y * high) for x, y in points] if points and wide and high else None,
    )


@router.get("/faces-to-name")
def faces_to_name(
    library: Library,
    show: Literal["clear", "unclear", "ignored"] = "clear",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> FacesToName:
    def read(session: Session) -> FacesToName:
        unplaced = (
            Representation.state == RepresentationState.ACTIVE,
            Representation.identity_id.is_(None),
            Observation.state == ObservationState.ACTIVE,
            Source.state == SourceState.ACTIVE,
            Source.kind.in_(LISTED),
        )
        aside = Representation.ignored_at.is_not(None)
        listed = aside if show == "ignored" else ~aside
        rows = (
            session.execute(
                select(Representation, Observation, Source)
                .join(Observation, Observation.id == Representation.observation_id)
                .join(Source, Source.id == Observation.source_id)
                .where(*unplaced, listed)
                # (pictures first: one long video can hold more faces than MAX_FACES)
                .order_by(Source.kind == SourceKind.VIDEO, Representation.id)
                .limit(MAX_FACES)
                .execution_options(populate_existing=True)
            )
            .tuples()
            .all()
        )
        everyone, ignored = session.execute(
            select(func.count(), func.count(Representation.ignored_at))
            .select_from(Representation)
            .join(Observation, Observation.id == Representation.observation_id)
            .join(Source, Source.id == Observation.source_id)
            .where(*unplaced)
        ).one()
        boxes = {r.id: o for r, o, _ in rows}
        unclear = {r.id for r, o, source in rows if _unclear(o, source)}
        faces = []
        space_of = {}
        for r, o, _ in rows:
            assert r.vector is not None  # (only an erased representation has none)
            space_of[r.id] = r.representation_space_id
            faces.append(
                Face(
                    id=r.id,
                    source_id=o.source_id,
                    vector=decode_vector(r.vector, r.vector_dimension),
                    moment=o.timestamp_ms,
                )
            )
        groups: list[list[Face]] = []
        people: dict[uuid.UUID, list[uuid.UUID]] = {}  # of each space
        scores: dict[uuid.UUID, NDArray[np.float32]] = {}  # of each face, for those people
        for space in sorted(set(space_of.values())):  # (vectors of different models cannot be
            # compared)
            here = [f for f in faces if space_of[f.id] == space]
            groups += lookalike_groups(here)
            if show != "ignored":  # (nobody is offered for a face put aside)
                people[space], alike = likeness_to_people(
                    session, space, np.stack([f.vector for f in here])
                )
                scores |= {f.id: row for f, row in zip(here, alike, strict=True)}
        groups.sort(key=lambda g: (-len(g), g[0].id.int))
        # (two are enough: a clear person is the closest one, ahead of the next by the margin)
        hints: dict[uuid.UUID, list[Hint]] = {f.id: [] for f in faces}
        for face_id, row in scores.items():
            hints[face_id] = [Hint(*near) for near in closest(people[space_of[face_id]], row, 2)]

        def suggestion(group: list[Face]) -> uuid.UUID | None:
            return group_suggestion(
                [hints[f.id] for f in group],
                match_threshold=MATCHING["match_threshold"],
                margin=MATCHING["margin"],
            )

        def score(face: Face, who: uuid.UUID | None) -> float | None:
            """How close the face looks to the person suggested for its group."""
            if who is None:
                return None
            return float(scores[face.id][people[space_of[face.id]].index(who)])

        offered = {group[0].id: suggestion(group) for group in groups}
        # One clear face, or a person it resembles, is enough to show the group with the clear ones.
        doubtful = {
            group[0].id
            for group in groups
            if show != "ignored"
            and offered[group[0].id] is None
            and all(f.id in unclear for f in group)
        }
        wanted = [g for g in groups if (g[0].id in doubtful) == (show == "unclear")]
        # Those with someone to suggest first: after naming a person, their other groups are on top.
        wanted.sort(key=lambda g: offered[g[0].id] is None)
        shown = wanted[offset : offset + limit]
        people_shown = {who for g in shown if (who := offered[g[0].id]) is not None}
        names = person_references(session, list(people_shown))
        page: list[Lookalikes] = []
        for group in shown:
            who = offered[group[0].id]
            page.append(
                Lookalikes(
                    id=str(group[0].id),
                    suggested=None
                    if who is None
                    else Suggested(identity_id=str(who), person=names.get(who)),
                    faces=[
                        FaceToName(
                            representation_id=str(f.id),
                            source_id=str(f.source_id),
                            bounding_box=BoundingBox(
                                x=boxes[f.id].bbox_x,
                                y=boxes[f.id].bbox_y,
                                width=boxes[f.id].bbox_width,
                                height=boxes[f.id].bbox_height,
                            ),
                            face_crop=face_picture(boxes[f.id]),
                            similarity=score(f, who),
                            clear=who is not None
                            and clear_person(
                                hints[f.id],
                                match_threshold=MATCHING["match_threshold"],
                                margin=MATCHING["margin"],
                            )
                            == who,
                        )
                        for f in group
                    ],
                )
            )
        return FacesToName(
            total_faces=ignored if show == "ignored" else everyone - ignored,
            ignored_faces=ignored,
            grouped_faces=len(rows),
            unclear_faces=sum(len(g) for g in groups if g[0].id in doubtful),
            total_groups=len(wanted),
            groups=page,
        )

    return library.unit_of_work.read(read)


def _on_screen(session: Session, ids: list[uuid.UUID]) -> Sequence[Representation]:
    """Those of the faces whose picture or video the screen lists."""
    return session.scalars(
        select(Representation)
        .join(Observation, Observation.id == Representation.observation_id)
        .join(Source, Source.id == Observation.source_id)
        .where(
            Representation.id.in_(ids),
            Source.state == SourceState.ACTIVE,
            Source.kind.in_(LISTED),
        )
    ).all()


def _faces_changed(ids: list[str]) -> ApiError:
    return ApiError(
        409,
        "FACES_CHANGED",
        f"Nothing was saved: {len(ids)} of these faces changed since you opened "
        "this screen. Reload and look again.",
        details={"representation_ids": ids},
    )


class NameFaces(BaseModel):
    representation_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=NAME_AT_ONCE)]
    identity_id: uuid.UUID | None = None  # someone already in the library, or
    new_person_name: Name | None = None  # one new person, with this name, or
    person_id: uuid.UUID | None = None  # someone known by name only: their first faces
    allow_same_name: bool = False  # the new person shares a name with someone else

    @model_validator(mode="after")
    def _one_target_and_no_face_twice(self) -> Self:
        targets = (self.identity_id, self.new_person_name, self.person_id)
        if sum(target is not None for target in targets) != 1:
            raise ValueError("give one of identity_id, new_person_name and person_id")
        if len(set(self.representation_ids)) != len(self.representation_ids):
            raise ValueError("a face is named once")
        return self


class Named(BaseModel):
    identity_id: str
    occurrence_ids: list[str]


@router.post("/faces-to-name/name")
def name_faces(
    body: NameFaces,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
) -> Named:
    settings = backend.settings

    def write(session: Session) -> Named:
        if body.identity_id is not None:
            target = session.get(Identity, body.identity_id)
            if target is None or target.state != IdentityState.ACTIVE:
                raise identity_not_found(body.identity_id)
        if body.person_id is not None:
            person = session.get(Person, body.person_id)
            if person is None or person.state != PersonState.ACTIVE:
                raise person_not_found(body.person_id)
        shown = {face.id for face in _on_screen(session, body.representation_ids)}
        identity_id = body.identity_id
        occurrences: list[str] = []
        changed: list[str] = []
        for face in body.representation_ids:
            try:
                if face not in shown:
                    raise IdentityManagerError("the face is gone")
                # With no identity yet, the first face makes the new person's and the rest join it.
                occurrence = resolve_representation(
                    session, face, identity_id, new_id=settings.new_id, clock=settings.clock
                )
            except IdentityManagerError:
                changed.append(str(face))
                continue
            identity_id = occurrence.identity_id
            occurrences.append(str(occurrence.id))
        if changed:  # (raising rolls back every face already resolved above)
            raise _faces_changed(changed)
        assert identity_id is not None
        if body.new_person_name is not None:
            try:
                name_identity(
                    session, identity_id, body.new_person_name,
                    allow_same_name=body.allow_same_name,
                    new_id=settings.new_id, clock=settings.clock,
                )  # fmt: skip
            except NameInUseError as error:  # (rolls back the faces too)
                raise name_in_use(error) from None
        elif body.person_id is not None:
            assign_identity_to_person(
                session, identity_id, body.person_id,
                new_id=settings.new_id, clock=settings.clock,
            )  # fmt: skip
        return Named(identity_id=str(identity_id), occurrence_ids=occurrences)

    result = library.unit_of_work.write(write)
    backend.announce("identity.updated", "identity", result.identity_id)
    return result


class IgnoreFaces(BaseModel):
    representation_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=NAME_AT_ONCE)]
    ignored: bool = True  # False puts them back


@router.post("/faces-to-name/ignore", status_code=204)
def ignore_faces(
    body: IgnoreFaces, library: Library, backend: Annotated[Backend, Depends(get_backend)]
) -> None:
    """Put faces aside, or back, all or none. They are still kept, searched and nameable."""

    def write(session: Session) -> None:
        now = backend.settings.clock() if body.ignored else None
        unplaced = {
            face.id: face
            for face in _on_screen(session, body.representation_ids)
            if face.state == RepresentationState.ACTIVE and face.identity_id is None
        }
        if gone := [str(i) for i in body.representation_ids if i not in unplaced]:
            raise _faces_changed(gone)
        for face in unplaced.values():
            face.ignored_at = now

    library.unit_of_work.write(write)
