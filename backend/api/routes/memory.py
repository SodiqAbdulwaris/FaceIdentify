"""Identities and occurrences, read-only (API sections 8, 9 and 11; M4 W3.5).

What a person sees is what has been made authoritative. An observation, occurrence or identity that
is still `PENDING` (a run's private output) is never listed or returned, whatever its ids; only
`ACTIVE` ones are. A representative observation that is not `ACTIVE` is simply absent. Bounding
boxes are the normalized coordinates the pipeline stored. No face crops exist yet, so `face_crop`
is always `null` (the field is in the contract so it does not change when they do).
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from backend.api.dependencies import Library
from backend.api.errors import ApiError
from backend.api.pagination import (
    Page,
    PageQuery,
    created_cursor,
    created_key,
    older_than,
    paginate,
)
from backend.api.routes.sources import MediaReference, require_visible_source
from backend.app.identities.models import (
    Evidence,
    EvidenceKind,
    EvidenceRepresentation,
    EvidenceRepresentationRole,
    Identity,
    IdentityState,
)
from backend.app.memory.models import (
    Observation,
    ObservationState,
    Occurrence,
    OccurrenceState,
    Representation,
)
from backend.app.people.models import AssociationState, IdentityPersonAssociation, Person
from backend.app.recognition.reasoner import EVIDENCE_SCHEMA_VERSION
from backend.app.sources.models import Source, SourceState

router = APIRouter(tags=["memory"])


class BoundingBox(BaseModel):
    x: float
    y: float
    width: float
    height: float


class ObservationBrief(BaseModel):
    id: str
    source_id: str
    bounding_box: BoundingBox
    face_crop: MediaReference | None


class PersonReference(BaseModel):
    id: str
    display_name: str
    revision: int


Placement = Literal["AUTOMATIC_MATCH", "AUTOMATIC_NEW", "USER"]
_NOT_PLACED: tuple[Placement | None, float | None, float | None] = (None, None, None)


class OccurrenceSummary(BaseModel):
    id: str
    source_id: str
    source_display_name: str
    source_type: str  # IMAGE, VIDEO or CAMERA
    identity_id: str
    kind: str
    representative_observation: ObservationBrief | None
    person: PersonReference | None
    # The Source is in the Recycle Bin: its faces stay in memory, counts and search, marked.
    source_recycled: bool
    # How the face got here: "AUTOMATIC_MATCH" (recognition matched it to this identity),
    # "AUTOMATIC_NEW" (the first face, which made this identity), "USER" (a person confirmed,
    # moved or placed it; this wins over any automatic decision). None: no recorded decision.
    placement: Placement | None
    # The score behind an AUTOMATIC_MATCH, from its Evidence (no margin with one candidate).
    match_similarity: float | None
    match_margin: float | None
    # A video appearance (kind TRACK): when it starts and ends in the video. None for an image.
    start_ms: int | None
    end_ms: int | None
    created_at: datetime


class IdentitySummary(BaseModel):
    id: str
    state: str
    revision: int
    person: PersonReference | None
    representative_observation: ObservationBrief | None
    occurrence_count: int
    source_count: int
    created_at: datetime
    activated_at: datetime | None


def identity_not_found(identity_id: uuid.UUID) -> ApiError:
    return ApiError(
        404, "IDENTITY_NOT_FOUND", "The requested identity could not be found.",
        details={"identity_id": str(identity_id)},
    )  # fmt: skip


def _representatives(session: Session, ids: list[uuid.UUID | None]) -> dict[uuid.UUID, Observation]:
    wanted = [i for i in ids if i is not None]
    return {o.id: o for o in session.scalars(select(Observation).where(Observation.id.in_(wanted)))}


def face_picture(observation: Observation) -> MediaReference | None:
    """Where a face's own picture is served. None for a face in an image: the screen cuts it out."""
    if observation.face_crop_artifact_id is not None:  # a camera face: its crop was kept
        picture_id = observation.face_crop_artifact_id
        url = f"/api/v1/cameras/{observation.source_id}/faces/{observation.id}/crop"
    elif observation.timestamp_ms is not None:  # a video face: cut from its frame when asked for
        picture_id = observation.id
        url = f"/api/v1/sources/{observation.source_id}/faces/{observation.id}/crop"
    else:
        return None
    return MediaReference(id=str(picture_id), kind="FACE_CROP", url=url, content_type="image/jpeg")


def _brief(
    observations: dict[uuid.UUID, Observation], observation_id: uuid.UUID | None
) -> ObservationBrief | None:
    observation = None if observation_id is None else observations.get(observation_id)
    if observation is None or observation.state != ObservationState.ACTIVE:
        return None
    return ObservationBrief(
        id=str(observation.id),
        source_id=str(observation.source_id),
        bounding_box=BoundingBox(
            x=observation.bbox_x,
            y=observation.bbox_y,
            width=observation.bbox_width,
            height=observation.bbox_height,
        ),
        face_crop=face_picture(observation),
    )


# --- occurrences ----------------------------------------------------------------------------


# What a person decided about a face (a correction, a merge, a split) outranks any automatic
# decision, whatever their timestamps: a person's word is the later fact by definition.
_BY_A_PERSON = (
    EvidenceKind.USER_CORRECTION,
    EvidenceKind.IDENTITY_MERGED,
    EvidenceKind.IDENTITY_SPLIT,
)
_DECIDING = (EvidenceKind.IDENTITY_CREATED, EvidenceKind.IDENTITY_MATCHED, *_BY_A_PERSON)


def _match_score(evidence: Evidence) -> tuple[float | None, float | None]:
    """The similarity and margin an automatic match was made on, when its Evidence says (version 1
    of the recognition payload); an entry written otherwise gives nothing, never an error."""
    payload = evidence.payload_json
    if evidence.payload_schema_version != EVIDENCE_SCHEMA_VERSION or not isinstance(payload, dict):
        return None, None
    chosen = [
        c
        for c in payload.get("candidates") or []
        if isinstance(c, dict) and c.get("identity_id") == payload.get("identity_id")
    ]
    similarity = chosen[0].get("similarity") if chosen else None
    margin = payload.get("margin")
    return (
        similarity if isinstance(similarity, int | float) else None,
        margin if isinstance(margin, int | float) else None,
    )


def _placements(
    session: Session, occurrences: Sequence[Occurrence]
) -> dict[uuid.UUID, tuple[Placement | None, float | None, float | None]]:
    """How each occurrence was placed, read from the Evidence that cites its representative face.

    A user correction outranks an automatic decision whatever their timestamps: a person's word is
    the later fact by definition, and equal clock readings must not decide it."""
    observation_of = {
        o.id: o.representative_observation_id
        for o in occurrences
        if o.representative_observation_id is not None
    }
    rows = session.execute(
        select(Representation.observation_id, Evidence)
        .join(EvidenceRepresentation, EvidenceRepresentation.representation_id == Representation.id)
        .join(Evidence, Evidence.id == EvidenceRepresentation.evidence_id)
        .where(
            Representation.observation_id.in_(set(observation_of.values())),
            EvidenceRepresentation.role == EvidenceRepresentationRole.SUBJECT,
            Evidence.kind.in_(_DECIDING),
        )
        .order_by(Evidence.created_at, Evidence.id)
    ).tuples()
    by_observation: dict[uuid.UUID, list[Evidence]] = {}
    for observation_id, evidence in rows:
        by_observation.setdefault(observation_id, []).append(evidence)
    placements: dict[uuid.UUID, tuple[Placement | None, float | None, float | None]] = {}
    for occurrence_id, observation_id in observation_of.items():
        decided = by_observation.get(observation_id, [])
        if any(e.kind in _BY_A_PERSON for e in decided):
            placements[occurrence_id] = ("USER", None, None)
            continue
        if decided:  # (only matched or created rows are left here: the latest one decides)
            latest = decided[-1]
            placements[occurrence_id] = (
                ("AUTOMATIC_MATCH", *_match_score(latest))
                if latest.kind == EvidenceKind.IDENTITY_MATCHED
                else ("AUTOMATIC_NEW", None, None)
            )
    return placements


def occurrence_summaries(
    session: Session, rows: Sequence[tuple[Occurrence, Source]]
) -> list[OccurrenceSummary]:
    placements = _placements(session, [occ for occ, _ in rows])
    observations = _representatives(session, [occ.representative_observation_id for occ, _ in rows])
    people = person_references(session, [occ.identity_id for occ, _ in rows])
    # A video face that was placed by hand before 2026-12-31 has no time of its own; its
    # observation has it.
    seen: dict[uuid.UUID | None, int | None] = {i: o.timestamp_ms for i, o in observations.items()}

    def time(own: int | None, occ: Occurrence) -> int | None:
        return seen.get(occ.representative_observation_id) if own is None else own

    return [
        OccurrenceSummary(
            id=str(occ.id),
            source_id=str(occ.source_id),
            source_display_name=source.display_name,
            source_type=source.kind,
            identity_id=str(occ.identity_id),
            kind=occ.kind,
            representative_observation=_brief(observations, occ.representative_observation_id),
            person=people.get(occ.identity_id),
            source_recycled=source.state == SourceState.RECYCLED,
            placement=placements.get(occ.id, _NOT_PLACED)[0],
            match_similarity=placements.get(occ.id, _NOT_PLACED)[1],
            match_margin=placements.get(occ.id, _NOT_PLACED)[2],
            start_ms=time(occ.start_timestamp_ms, occ),
            end_ms=time(occ.end_timestamp_ms, occ),
            created_at=occ.created_at,
        )
        for occ, source in rows
    ]


def _occurrence_page(
    session: Session, query: Select[tuple[Occurrence, Source]], page: PageQuery, context: str
) -> Page[OccurrenceSummary]:
    after = created_cursor(page.cursor, context)
    query = query.where(Occurrence.state == OccurrenceState.ACTIVE)
    if after is not None:
        query = query.where(older_than(Occurrence.created_at, Occurrence.id, after))
    rows = (
        session.execute(
            query.order_by(Occurrence.created_at.desc(), Occurrence.id.desc())
            .limit(page.limit + 1)
            .execution_options(populate_existing=True)
        )
        .tuples()
        .all()
    )
    summaries = {s.id: s for s in occurrence_summaries(session, rows)}
    return paginate(
        rows,
        page.limit,
        context=context,
        key=lambda row: created_key(row[0].created_at, row[0].id),
        item=lambda row: summaries[str(row[0].id)],
    )


def _occurrences() -> Select[tuple[Occurrence, Source]]:
    return select(Occurrence, Source).join(Source, Source.id == Occurrence.source_id)


@router.get("/sources/{source_id}/occurrences")
def source_occurrences(
    source_id: uuid.UUID, library: Library, page: PageQuery
) -> Page[OccurrenceSummary]:
    def read(session: Session) -> Page[OccurrenceSummary]:
        require_visible_source(session, source_id)
        return _occurrence_page(
            session,
            _occurrences().where(Occurrence.source_id == source_id),
            page,
            f"occurrences:source:{source_id}",
        )

    return library.unit_of_work.read(read)


@router.get("/identities/{identity_id}/occurrences")
def identity_occurrences(
    identity_id: uuid.UUID, library: Library, page: PageQuery
) -> Page[OccurrenceSummary]:
    def read(session: Session) -> Page[OccurrenceSummary]:
        _active_identity(session, identity_id)
        return _occurrence_page(
            session,
            _occurrences().where(Occurrence.identity_id == identity_id),
            page,
            f"occurrences:identity:{identity_id}",
        )

    return library.unit_of_work.read(read)


# --- identities -----------------------------------------------------------------------------


def _active_identity(session: Session, identity_id: uuid.UUID) -> Identity:
    identity = session.get(Identity, identity_id, populate_existing=True)
    if identity is None or identity.state != IdentityState.ACTIVE:
        raise identity_not_found(identity_id)
    return identity


def person_references(
    session: Session, identity_ids: list[uuid.UUID]
) -> dict[uuid.UUID, PersonReference]:
    """Who each identity is named as, for those that are named."""
    return {
        identity_id: PersonReference(
            id=str(person.id), display_name=person.display_name, revision=person.revision
        )
        for identity_id, person in session.execute(
            select(IdentityPersonAssociation.identity_id, Person)
            .join(Person, Person.id == IdentityPersonAssociation.person_id)
            .where(
                IdentityPersonAssociation.identity_id.in_(identity_ids),
                IdentityPersonAssociation.state == AssociationState.ACTIVE,
            )
            .execution_options(populate_existing=True)
        ).tuples()
    }


def identity_summaries(session: Session, identities: list[Identity]) -> list[IdentitySummary]:
    ids = [identity.id for identity in identities]
    counts = {
        identity_id: (occurrences, sources)
        for identity_id, occurrences, sources in session.execute(
            select(
                Occurrence.identity_id,
                func.count(Occurrence.id),
                func.count(func.distinct(Occurrence.source_id)),
            )
            .where(Occurrence.identity_id.in_(ids), Occurrence.state == OccurrenceState.ACTIVE)
            .group_by(Occurrence.identity_id)
        )
    }
    observations = _representatives(session, [i.representative_observation_id for i in identities])
    people = person_references(session, ids)
    return [
        IdentitySummary(
            id=str(identity.id),
            state=identity.state,
            revision=identity.revision,
            person=people.get(identity.id),
            representative_observation=_brief(observations, identity.representative_observation_id),
            occurrence_count=counts.get(identity.id, (0, 0))[0],
            source_count=counts.get(identity.id, (0, 0))[1],
            created_at=identity.created_at,
            activated_at=identity.activated_at,
        )
        for identity in identities
    ]


@router.get("/identities")
def list_identities(library: Library, page: PageQuery) -> Page[IdentitySummary]:
    context = "identities"
    after = created_cursor(page.cursor, context)

    def read(session: Session) -> Page[IdentitySummary]:
        query = select(Identity).where(Identity.state == IdentityState.ACTIVE)
        if after is not None:
            query = query.where(older_than(Identity.created_at, Identity.id, after))
        identities = list(
            session.scalars(
                query.order_by(Identity.created_at.desc(), Identity.id.desc())
                .limit(page.limit + 1)
                .execution_options(populate_existing=True)
            )
        )
        summaries = {s.id: s for s in identity_summaries(session, identities)}
        return paginate(
            identities,
            page.limit,
            context=context,
            key=lambda identity: created_key(identity.created_at, identity.id),
            item=lambda identity: summaries[str(identity.id)],
        )

    return library.unit_of_work.read(read)


@router.get("/identities/{identity_id}")
def get_identity(identity_id: uuid.UUID, library: Library) -> IdentitySummary:
    def read(session: Session) -> IdentitySummary:
        return identity_summaries(session, [_active_identity(session, identity_id)])[0]

    return library.unit_of_work.read(read)
