"""Face search: `POST /api/v1/search/face` (API and Contracts section 12.2; M5 step 5b; TST-056).

A query, never an ingest: the picture is read, its faces are looked up in the memory and the
answer is made, with nothing written (see `backend.app.recognition.face_query`). The picture
comes either as JSON `{"path": "..."}` (a file on this computer, read once and never copied) or
as the image bytes themselves in the body. Every face found gets its own answer. A match the
policy accepts would be an `IDENTITY_ANSWER`; otherwise the nearest known people are offered as
`POSSIBLE_PEOPLE`, with their similarity (a cosine similarity, not a probability), and a face
nobody resembles is `UNKNOWN`.
"""

import json
import uuid
from typing import Annotated, Any, Literal

import anyio
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.dependencies import Library, get_backend
from backend.api.errors import ApiError
from backend.api.routes.memory import BoundingBox, IdentitySummary, identity_summaries
from backend.api.routes.processing import processing_settings
from backend.api.routes.sources import heic_converter, media_limits
from backend.api.startup import (
    Backend,
    MediaLimits,
    ProcessingSettings,
    ProcessingUnavailableError,
)
from backend.app.identities.models import Identity
from backend.app.lifecycle import OpenLibrary
from backend.app.processing.configuration import ProcessingConfigurationError
from backend.app.recognition.face_query import FaceQuery, FaceQueryResult, QueriedFace
from backend.app.recognition.reasoner import RecognitionOutcome
from backend.app.recognition.search_crops import search_crops
from backend.app.runtime.perception_client import PerceptionError
from backend.app.runtime.worker_config import RuntimeUnavailableError
from backend.infrastructure.indexing.representation_index import IndexUnusableError
from backend.infrastructure.media.image import (
    CorruptImageError,
    ImageTooLargeError,
    UnsupportedImageError,
    read_at_most,
)
from backend.infrastructure.media.video import MediaToolsMissingError
from backend.infrastructure.storage.local_path import open_local
from backend.ml.contracts.protocol import ContractError
from backend.ml.supervisor.supervisor import MLUnavailableError, WorkerFailedError

router = APIRouter(tags=["search"])


class PossiblePerson(BaseModel):
    identity: IdentitySummary
    # The best cosine similarity to any remembered face of them. Not a probability.
    similarity: float
    matching_faces: int


class FaceAnswer(BaseModel):
    index: int
    bounding_box: BoundingBox
    detection_score: float
    status: Literal["IDENTITY_ANSWER", "POSSIBLE_PEOPLE", "UNKNOWN"]
    reason: str
    identity_answer: IdentitySummary | None
    possible_people: list[PossiblePerson]
    # False when the index could not be trusted to hold the nearest faces (it was catching up).
    retrieval_complete: bool


class FaceRanking(BaseModel):
    plan: str
    policy_version: str
    similarity: str


class SearchCrop(BaseModel):
    index: int
    status: Literal["available", "limit", "unavailable"]
    mime_type: Literal["image/jpeg"] | None = None
    data_base64: str | None = None
    placement: BoundingBox | None = None


class FaceSearchResponse(BaseModel):
    faces: list[FaceAnswer]
    ranking: FaceRanking
    crops: list[SearchCrop] | None = None


# How many nearest faces a search looks at, so several people can be ranked (the processing
# shortlist is small because it only has to judge one match). Agent decision, M5 step 8.
SEARCH_SHORTLIST = 50

# A JSON body only names a file; anything longer than this is not one.
JSON_BODY_LIMIT = 8192


def too_large() -> ApiError:
    return ApiError(413, "MEDIA_TOO_LARGE", "The image is larger than is allowed.")


def _read_query(raw: bytes, content_type: str, limits: MediaLimits) -> bytes:
    """The picture's bytes: the body itself, or the file a JSON body names.

    Trust boundary: the bearer token already lets its holder read any file on this computer
    through import, so a local path is accepted, but one that leads off this computer is refused
    before anything is read: a UNC or device form, a mapped network drive, or a link or junction
    along the way that points at one (issue #174; `local_target`). It could make this computer
    reach out and authenticate to another one, and no network location is approved. The resolved
    local file is what is opened, checked once open to be that file on a local volume (a link
    planted between the check and the open is still followed by the open, but nothing is read from
    it), through one handle and never more than the limit, whatever it grows into after a check.
    """
    if "json" not in content_type:
        return raw
    try:
        path = json.loads(raw)["path"]
        if not isinstance(path, str):
            raise ValueError
        handle = open_local(path)
        if handle is None:
            raise ApiError(
                400, "QUERY_PATH_NOT_LOCAL",
                "A picture on another computer or a network drive cannot be searched by its path. "
                "Copy it to this computer, or choose it again so it is sent as bytes.",
            )  # fmt: skip
        with handle:
            data = read_at_most(handle, limits.max_bytes)
    except (ValueError, KeyError, TypeError, OSError):
        raise ApiError(400, "QUERY_IMAGE_UNREADABLE", "The image could not be read.") from None
    if len(data) > limits.max_bytes:
        raise too_large()
    return data


def _answer(session: Session, result: FaceQueryResult) -> FaceSearchResponse:
    wanted = {
        group.identity_id
        for face in result.faces
        for group in face.decision.assessment.groups
        if group.identity_id is not None
    }
    rows = list(session.scalars(select(Identity).where(Identity.id.in_(wanted)))) if wanted else []
    summaries = {uuid.UUID(s.id): s for s in identity_summaries(session, rows)}

    def one(face: QueriedFace) -> FaceAnswer:
        decision = face.decision
        possible = [
            PossiblePerson(
                identity=summaries[group.identity_id],
                similarity=group.best_similarity,
                matching_faces=len(group.members),
            )
            for group in decision.assessment.groups
            if group.identity_id in summaries
        ]
        accepted = (
            summaries.get(decision.identity_id)
            if decision.outcome == RecognitionOutcome.MATCH_EXISTING and decision.identity_id
            else None
        )
        x0, y0, x1, y1 = face.box
        return FaceAnswer(
            index=face.index,
            bounding_box=BoundingBox(x=x0, y=y0, width=x1 - x0, height=y1 - y0),
            detection_score=face.detection_score,
            status="IDENTITY_ANSWER" if accepted else "POSSIBLE_PEOPLE" if possible else "UNKNOWN",
            reason=decision.reason.value,
            identity_answer=accepted,
            possible_people=possible,
            retrieval_complete=decision.assessment.complete,
        )

    return FaceSearchResponse(
        faces=[one(face) for face in result.faces],
        ranking=FaceRanking(
            plan="FACE_QUERY",
            policy_version=result.policy_version,
            similarity=result.interpretation,
        ),
    )


_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "required": ["path"],
                    "properties": {"path": {"type": "string"}},
                }
            },
            "image/*": {"schema": {"type": "string", "format": "binary"}},
            "application/octet-stream": {"schema": {"type": "string", "format": "binary"}},
        },
    }
}


@router.post("/search/face", openapi_extra=_BODY, response_model_exclude_unset=True)
async def search_face(
    request: Request,
    response: Response,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
    limits: Annotated[MediaLimits, Depends(media_limits)],
    include_crops: bool = False,
) -> FaceSearchResponse:
    settings = processing_settings(backend)
    if not backend.face_search_slots.acquire(blocking=False):
        raise ApiError(
            429, "FACE_SEARCH_BUSY", "Other pictures are being searched. Try again in a moment.",
            retryable=True,
        )  # fmt: skip
    try:
        if include_crops:
            response.headers["Cache-Control"] = "no-store"
        return await _search(request, library, backend, limits, settings, include_crops)
    finally:
        backend.face_search_slots.release()


async def _search(
    request: Request,
    library: Library,
    backend: Backend,
    limits: MediaLimits,
    settings: ProcessingSettings,
    include_crops: bool,
) -> FaceSearchResponse:
    content_type = request.headers.get("content-type", "")
    ceiling = JSON_BODY_LIMIT if "json" in content_type else limits.max_bytes
    received = bytearray()
    async for chunk in request.stream():  # (counted as it arrives: nothing over the limit is kept)
        if len(received) + len(chunk) > ceiling:
            raise too_large()
        received += chunk
    raw = bytes(received)
    del received  # (one copy, not two, while the picture waits for the worker)

    return await anyio.to_thread.run_sync(
        lambda: search_picture(
            library, settings, _read_query(raw, content_type, limits), include_crops
        )
    )


def _query(library: OpenLibrary, settings: ProcessingSettings) -> FaceQuery:
    return FaceQuery(
        library.unit_of_work,
        packages=library.packages,
        client_for=settings.client_for,
        global_index_for=library.coordinator.open_for_recognition,
        exclusive=library.coordinator.exclusive,
        planner=settings.planner,
        request_for=settings.request_for,
        max_pixels=settings.max_pixels,
        recognition_k=max(settings.recognition_k, SEARCH_SHORTLIST),
        heic=heic_converter(library),
    )


@router.post("/search/face/warm", status_code=204)
def warm_face_search(library: Library, backend: Annotated[Backend, Depends(get_backend)]) -> None:
    """Start what a face search needs, so that the first one does not wait for it. What cannot be
    started is not an error here: the search itself says why.

    Once for as long as the app is open: a worker that fails may only be started again so often,
    and those tries are kept for what a person asks for."""
    if not backend.face_search_warmed.acquire(blocking=False):
        return
    try:
        _query(library, processing_settings(backend)).warm()
    except (ApiError, ProcessingUnavailableError, ProcessingConfigurationError):
        backend.face_search_warmed.release()  # nothing was started: the models may come later
    except (
        RuntimeUnavailableError, PerceptionError, WorkerFailedError, MLUnavailableError,
        ContractError, IndexUnusableError, OSError,
    ):  # fmt: skip
        pass


def search_picture(
    library: OpenLibrary, settings: ProcessingSettings, image: bytes, include_crops: bool = False
) -> FaceSearchResponse:
    """Search the memory with one picture's faces (blocking; nothing is stored). Shared by
    the upload route and the search with a camera (M7 step 6)."""
    query = _query(library, settings)
    try:

        def finish(answer: FaceSearchResponse, pixels: Any) -> FaceSearchResponse:
            answer.crops = [SearchCrop(**crop) for crop in search_crops(pixels, answer.faces)]
            return answer

        return query.search(image, _answer, finish if include_crops else None)
    except UnsupportedImageError:
        raise ApiError(
            415,
            "MEDIA_FORMAT_UNSUPPORTED",
            "Only JPEG, PNG, BMP, WebP, AVIF and HEIC images are supported.",
        ) from None
    except CorruptImageError:
        raise ApiError(422, "MEDIA_CORRUPT", "The image could not be read.") from None
    except MediaToolsMissingError as error:
        raise ApiError(
            503,
            "MEDIA_TOOLS_UNAVAILABLE",
            f"FFmpeg is unavailable, so HEIC photos cannot be read. {error.advice}",
        ) from None
    except ImageTooLargeError:
        raise ApiError(
            413, "MEDIA_TOO_LARGE", "The image has more pixels than is allowed."
        ) from None
    except (ProcessingUnavailableError, ProcessingConfigurationError, RuntimeUnavailableError):
        raise ApiError(
            503, "PROCESSING_UNAVAILABLE", "No processing configuration is available."
        ) from None
    except (PerceptionError, WorkerFailedError, MLUnavailableError, ContractError):
        raise ApiError(
            503, "PERCEPTION_UNAVAILABLE", "The faces could not be looked for just now.",
            retryable=True,
        ) from None  # fmt: skip
    except IndexUnusableError:
        raise ApiError(
            503, "SEARCH_INDEX_UNAVAILABLE",
            "The memory's search index is not usable. It is rebuilt when the app starts.",
        ) from None  # fmt: skip
