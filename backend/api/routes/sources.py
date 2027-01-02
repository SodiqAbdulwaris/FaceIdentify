"""Sources: import an image, list and read sources, serve a source's original (API section 5, 21,
22, 29 and 30; M4 W3.2).

Routes are thin: each calls a use case or a repository and shapes the result as an API schema
(never a database row, never a filesystem path). They are plain `def`, so FastAPI runs the blocking
database and file work in a worker thread and the event loop stays free.

* `POST /sources/import` takes a path on this machine (the shell's native file picker supplies it;
  the sidecar is loopback-only and token-authenticated). `MANAGED` copies the bytes into the
  library, `REFERENCED` records a verified reference to the user's own file and never touches it.
  Import creates the source; it does not process it.
* The list is keyset-paginated, newest first, with the unique id as the tie-breaker.
* `GET /sources/{id}/media` streams the source's own original, with a content type and an ETag (its
  SHA-256), and answers `304` to a matching `If-None-Match`. It serves nothing else: the bytes come
  from the source's original artifact, never from a path the client names.
* A missing original is verified again when its source is opened (`GET /sources/{id}`) or processed,
  and on request (`POST /sources/{id}/recheck`); `POST /sources/{id}/relink` points a missing
  referenced original at the file the user located (issue #179, owner decision 2026-10-14). A
  recheck never scans the library and never accepts a file that differs from the recorded one.
"""

import io
import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Annotated, Any, BinaryIO, Literal, Self

import numpy as np
from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse, Response, StreamingResponse
from numpy.typing import NDArray
from PIL import Image
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from backend.api.dependencies import Library, get_backend
from backend.api.errors import ApiError
from backend.api.pagination import (
    Page,
    PageInfo,
    PageQuery,
    decode_cursor,
    encode_cursor,
    invalid_cursor,
)
from backend.api.startup import Backend, MediaLimits
from backend.app.cameras.encounters import CROP_MARGIN, crop_face
from backend.app.memory.models import Observation, ObservationState
from backend.app.processing.models import ProcessingRun
from backend.app.processing.video_chunks import VideoProcessing
from backend.app.sources.artifact_storage import ArtifactStateError, ArtifactStorageError
from backend.app.sources.export_source import (
    OriginalChangedError,
    export_copy,
    file_name,
    is_within,
)
from backend.app.sources.import_source import (
    AlreadyImportedError,
    ImportedSource,
    ImportFileError,
    ImportFileTooLargeError,
    ImportSourceUseCase,
    VideoImport,
)
from backend.app.sources.lifecycle import (
    SourceBusyError,
    SourceLifecycleError,
    recycle_source,
    restore_source,
)
from backend.app.sources.models import (
    Artifact,
    ArtifactState,
    Source,
    SourceKind,
    SourceState,
    StorageMode,
)
from backend.app.sources.permanent_delete import (
    PermanentSourceDeletion,
    SourceMissingError,
    SourceNotRecycledError,
)
from backend.app.sources.recheck import (
    OriginalUnreadableError,
    OriginalUnverifiableError,
    recheck_original,
)
from backend.app.sources.referenced_artifacts import RelinkMismatchError, relink_referenced_artifact
from backend.app.sources.repository import LibraryCursor, SourceRepository
from backend.infrastructure.media.frames import frame_at
from backend.infrastructure.media.heic import HeicConverter, ffmpeg_converter
from backend.infrastructure.media.image import (
    MIME_TYPES,
    CorruptImageError,
    ImageError,
    ImageTooLargeError,
    UnsupportedImageError,
    decode_image,
    read_at_most,
)
from backend.infrastructure.media.video import (
    CorruptVideoError,
    MediaToolsMissingError,
    UnsupportedVideoError,
    media_tools,
    probe_video,
)
from backend.infrastructure.storage.referenced import ReferencedFileError
from backend.ml.contracts.messages import Detection

router = APIRouter(prefix="/sources", tags=["sources"])

NOT_PROCESSED = "NOT_PROCESSED"
_CHUNK = 64 * 1024
# Photographs decoded at once for the screen: each can take a few hundred MB while it is open.
DECODING = threading.BoundedSemaphore(4)
PREVIEW_SIDE = 640  # of a picture in the Library: up to twice the size it is drawn at
FACE_SIDE = 192  # of a face with its margin: up to twice the size a tile is drawn at


# --- schemas --------------------------------------------------------------------------------


class MediaReference(BaseModel):
    """Media is referenced, never embedded or located by a path (API section 22)."""

    id: str
    kind: str
    url: str
    content_type: str | None


class ProcessingRunBrief(BaseModel):
    id: str
    state: str


class SourceSummary(BaseModel):
    id: str
    type: str
    display_name: str
    availability: str
    processing_status: str
    thumbnail: MediaReference | None
    created_at: datetime
    updated_at: datetime


class SourceDetail(SourceSummary):
    state: str
    storage_mode: str
    availability_reason: str | None  # why the original is not available; None when it is
    original: MediaReference | None
    width: int | None
    height: int | None
    duration_ms: int | None  # a video's length; None for an image
    mime_type: str | None
    size_bytes: int | None
    original_filename: str | None
    latest_processing_run: ProcessingRunBrief | None
    # The run whose result is current (its generation, persistence 12.1); None until one is
    # accepted. A source with one is reprocessed, not processed (API 5.4).
    current_processing_run_id: str | None
    recycled_at: datetime | None


class DeletionPending(BaseModel):
    """Permanent deletion began but is not finished: what is owed is retried at the next start."""

    state: str
    outstanding: list[str]


class ExportRequest(BaseModel):
    folder: str = Field(min_length=1)

    @field_validator("folder")
    @classmethod
    def _absolute(cls, value: str) -> str:
        if not Path(value).is_absolute():
            raise ValueError("an export folder must be absolute")
        return value


class ExportResult(BaseModel):
    file_name: str  # what the copy is called in the folder
    already_there: bool  # the folder had this very file: nothing was written


class RelinkRequest(BaseModel):
    path: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def _absolute(cls, value: str) -> str:
        if not Path(value).is_absolute():
            raise ValueError("a relink path must be absolute")
        return value


class ImportRequest(BaseModel):
    path: str = Field(min_length=1)
    storage_mode: Literal["MANAGED", "REFERENCED"] = "MANAGED"
    display_name: str | None = None
    # A whole folder is imported again when pictures were added to it: what the library (or its
    # recycle bin) has is then refused (`SOURCE_ALREADY_IMPORTED`). Managed imports only.
    skip_existing: bool = False

    @field_validator("path")
    @classmethod
    def _absolute(cls, value: str) -> str:
        if not Path(value).is_absolute():
            raise ValueError("an import path must be absolute")
        return value

    @model_validator(mode="after")
    def _only_copies_are_compared(self) -> Self:
        if self.skip_existing and self.storage_mode != "MANAGED":
            raise ValueError("only a copied file can be left out")
        return self


# --- shaping --------------------------------------------------------------------------------


def _original_reference(source: Source, artifact: Artifact) -> MediaReference | None:
    if artifact.state != ArtifactState.AVAILABLE:
        return None
    return MediaReference(
        id=str(source.id),
        kind="ORIGINAL",
        url=f"/api/v1/sources/{source.id}/media",
        content_type=artifact.mime_type,
    )


def _latest_runs(session: Session, source_ids: list[uuid.UUID]) -> dict[uuid.UUID, ProcessingRun]:
    rows = session.scalars(
        select(ProcessingRun)
        .where(ProcessingRun.source_id.in_(source_ids))
        .order_by(ProcessingRun.created_at.desc(), ProcessingRun.id.desc())
    )
    latest: dict[uuid.UUID, ProcessingRun] = {}
    for run in rows:
        latest.setdefault(run.source_id, run)
    return latest


def _summary(source: Source, artifact_state: str, run: ProcessingRun | None) -> dict[str, Any]:
    return {
        "id": str(source.id),
        "type": source.kind,
        "display_name": source.display_name,
        "availability": artifact_state,
        "processing_status": NOT_PROCESSED if run is None else run.state,
        "thumbnail": None,  # no thumbnails are generated yet
        "created_at": source.created_at,
        "updated_at": source.updated_at,
    }


def _detail(source: Source, artifact: Artifact, run: ProcessingRun | None) -> SourceDetail:
    return SourceDetail(
        **_summary(source, artifact.state, run),
        state=source.state,
        storage_mode=artifact.storage_mode,
        availability_reason=None
        if artifact.state == ArtifactState.AVAILABLE
        else artifact.failure_code,
        original=_original_reference(source, artifact),
        width=source.width,
        height=source.height,
        duration_ms=source.media_duration_ms,
        mime_type=artifact.mime_type,
        size_bytes=artifact.size_bytes,
        original_filename=artifact.original_filename,
        latest_processing_run=None
        if run is None
        else ProcessingRunBrief(id=str(run.id), state=run.state),
        current_processing_run_id=None
        if source.current_processing_run_id is None
        else str(source.current_processing_run_id),
        recycled_at=source.recycled_at,
    )


def _source_detail(session: Session, source_id: uuid.UUID) -> SourceDetail:
    row = session.execute(
        select(Source, Artifact)
        .join(Artifact, Artifact.id == Source.original_artifact_id)
        .where(Source.id == source_id, Source.state.not_in(GONE))
    ).one_or_none()
    if row is None:  # a permanently deleted Source is gone; only a tombstone remains
        raise source_not_found(source_id)
    source, artifact = row
    return _detail(source, artifact, _latest_runs(session, [source_id]).get(source_id))


_Move = Callable[..., Source]


def _move_source(session: Session, backend: Backend, source_id: uuid.UUID, move: _Move) -> bool:
    """Recycle or restore one Source inside the caller's write; False when it was already there."""
    source = require_media_source(session, source_id)
    target = SourceState.RECYCLED if move is recycle_source else SourceState.ACTIVE
    if source.state == target:
        return False
    try:
        move(session, source_id, expected_revision=source.revision, clock=backend.settings.clock)
    except SourceBusyError:
        raise ApiError(
            409, "SOURCE_BUSY", "The source is being processed; cancel that first.",
            details={"source_id": str(source_id)},
        ) from None  # fmt: skip
    except SourceLifecycleError:
        raise ApiError(
            409, "SOURCE_STATE_CONFLICT", "The source cannot be moved from its current state.",
            details={"source_id": str(source_id), "state": source.state},
        ) from None  # fmt: skip
    return True


# A Source in either state is not served by any route: while its deletion is pending it is already
# gone for every reader (the delete route itself reports what is still owed).
GONE = (SourceState.DELETING, SourceState.DELETED)


def gone_sources() -> Select[tuple[uuid.UUID]]:
    """The ids of Sources that no route serves (a subquery for readers of their runs and jobs)."""
    return select(Source.id).where(Source.state.in_(GONE))


def require_visible_source(session: Session, source_id: uuid.UUID) -> Source:
    """The Source, or `404 SOURCE_NOT_FOUND` if it does not exist or is being or was deleted."""
    source = session.get(Source, source_id)
    if source is None or source.state in GONE:
        raise source_not_found(source_id)
    return source


def require_media_source(session: Session, source_id: uuid.UUID) -> Source:
    """A visible image or video: the Source routes' lifecycle (recycle, restore, recheck,
    relink) is for imported media. A camera is managed through the camera routes (M7 step 1), so
    here it is `404 SOURCE_NOT_FOUND` like any other id these routes do not serve."""
    source = require_visible_source(session, source_id)
    if source.kind == SourceKind.CAMERA:
        raise source_not_found(source_id)
    return source


def source_not_found(source_id: uuid.UUID) -> ApiError:
    return ApiError(
        404, "SOURCE_NOT_FOUND", "The requested source could not be found.",
        details={"source_id": str(source_id)},
    )  # fmt: skip


def media_limits(backend: Annotated[Backend, Depends(get_backend)]) -> MediaLimits:
    if backend.media_limits is None:
        raise ApiError(503, "IMPORT_UNAVAILABLE", "Importing is not configured.")
    return backend.media_limits


Limits = Annotated[MediaLimits, Depends(media_limits)]


def heic_converter(library: Any) -> HeicConverter:
    """What decodes a HEIC photograph: the pinned FFmpeg, found when one arrives."""
    return ffmpeg_converter(lambda: media_tools(library.roots.local_state_root))


# --- routes ---------------------------------------------------------------------------------


@router.post("/import", status_code=201)
def import_source(
    body: ImportRequest,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
    limits: Limits,
) -> SourceDetail:
    use_case = ImportSourceUseCase(
        library.unit_of_work,
        library.store,
        new_id=backend.settings.new_id,
        clock=backend.settings.clock,
        max_pixels=limits.max_pixels,
        max_bytes=limits.max_bytes,
        video=lambda: VideoImport(
            partial(probe_video, media_tools(library.roots.local_state_root)),
            limits.max_video_bytes,
        ),
        heic=heic_converter(library),
    )
    path = Path(body.path)
    try:
        imported: ImportedSource = (
            use_case.import_managed(
                path, display_name=body.display_name, skip_existing=body.skip_existing
            )
            if body.storage_mode == "MANAGED"
            else use_case.import_referenced(path, display_name=body.display_name)
        )
    except AlreadyImportedError:
        raise ApiError(
            409, "SOURCE_ALREADY_IMPORTED", "This file is in your library or its recycle bin."
        ) from None
    except ImportFileTooLargeError:
        raise ApiError(
            413, "SOURCE_FILE_TOO_LARGE", "The file is larger than is allowed."
        ) from None
    except ImportFileError:
        raise ApiError(400, "SOURCE_FILE_UNREADABLE", "The file could not be read.") from None
    except ReferencedFileError:
        raise ApiError(400, "REFERENCED_FILE_INVALID", "The file cannot be referenced.") from None
    except UnsupportedImageError:
        raise ApiError(
            415,
            "MEDIA_FORMAT_UNSUPPORTED",
            "Only JPEG, PNG, BMP, WebP, AVIF and HEIC images are supported.",
        ) from None
    except CorruptImageError:
        raise ApiError(422, "MEDIA_CORRUPT", "The image could not be read.") from None
    except UnsupportedVideoError:
        raise ApiError(
            415,
            "MEDIA_FORMAT_UNSUPPORTED",
            "Only MP4, MOV, MKV, WebM and AVI videos with a video stream are supported.",
        ) from None
    except CorruptVideoError:
        raise ApiError(422, "MEDIA_CORRUPT", "The video could not be read.") from None
    except MediaToolsMissingError as error:
        raise ApiError(
            503,
            "MEDIA_TOOLS_UNAVAILABLE",
            f"FFmpeg is unavailable, so videos and HEIC photos cannot be read. {error.advice}",
        ) from None
    except ImageTooLargeError:
        raise ApiError(
            413, "MEDIA_TOO_LARGE", "The image has more pixels than is allowed."
        ) from None
    except ValueError:  # a blank display name: the only ValueError the use case raises itself
        raise ApiError(
            422, "VALIDATION_ERROR", "The request is not valid.",
            details={"fields": [{"location": ["body", "display_name"], "type": "value_error"}]},
        ) from None  # fmt: skip
    detail = library.unit_of_work.read(lambda session: _source_detail(session, imported.source_id))
    backend.announce("source.created", "source", detail.id)
    return detail


def _cursor_after(cursor: str | None, context: str) -> LibraryCursor | None:
    if cursor is None:
        return None
    key = decode_cursor(cursor, context)
    try:
        return LibraryCursor(datetime.fromisoformat(key[0]), uuid.UUID(key[1]))
    except (IndexError, TypeError, ValueError):
        raise invalid_cursor() from None


@router.get("")
def list_sources(
    library: Library,
    page: PageQuery,
    state: Annotated[Literal["ACTIVE", "RECYCLED"], Query()] = "ACTIVE",
) -> Page[SourceSummary]:
    context = f"sources:{state}"
    after = _cursor_after(page.cursor, context)

    def read(session: Session) -> Page[SourceSummary]:
        result = SourceRepository(session).library_page(state=state, limit=page.limit, after=after)
        latest = _latest_runs(session, [entry.source.id for entry in result.entries])
        items = [
            SourceSummary(**_summary(e.source, e.original_state, latest.get(e.source.id)))
            for e in result.entries
        ]
        next_cursor = (
            None
            if result.next_cursor is None
            else encode_cursor(
                context, [result.next_cursor.created_at.isoformat(), str(result.next_cursor.id)]
            )
        )
        return Page(
            items=items, page=PageInfo(next_cursor=next_cursor, has_more=next_cursor is not None)
        )

    return library.unit_of_work.read(read)


@router.delete("/{source_id}", status_code=204)
def recycle(
    source_id: uuid.UUID, library: Library, backend: Annotated[Backend, Depends(get_backend)]
) -> Response:
    """Logical recycle (API section 5.5): the Source leaves the library view, its bytes, memory and
    history stay. A repeat is harmless. Refused while the Source is being processed."""
    changed = library.unit_of_work.write(
        lambda session: _move_source(session, backend, source_id, recycle_source)
    )
    if changed:
        backend.announce("source.updated", "source", str(source_id))
    return Response(status_code=204)


@router.post("/{source_id}/restore")
def restore(
    source_id: uuid.UUID, library: Library, backend: Annotated[Backend, Depends(get_backend)]
) -> SourceDetail:
    """Bring a recycled Source back (API section 5.6), where possible. A repeat is harmless."""
    changed = library.unit_of_work.write(
        lambda session: _move_source(session, backend, source_id, restore_source)
    )
    if changed:
        backend.announce("source.updated", "source", str(source_id))
    return library.unit_of_work.read(lambda session: _source_detail(session, source_id))


@router.post(
    "/{source_id}/permanent-delete", status_code=204, responses={202: {"model": DeletionPending}}
)
def permanent_delete(
    source_id: uuid.UUID, library: Library, backend: Annotated[Backend, Depends(get_backend)]
) -> Response:
    """Delete a recycled Source for good (API section 5.7): its bytes, faces, vectors and runs go;
    the Evidence and the people the user named stay. `204` when nothing but the tombstone is left;
    `202` when part of it could not finish yet (a locked file), which is retried at the next start.
    A repeat is harmless."""
    deletion = PermanentSourceDeletion(
        library.session_factory, library.unit_of_work, library.eraser, library.store,
        clock=backend.settings.clock, new_id=backend.settings.new_id,
    )  # fmt: skip
    try:
        report = deletion.delete(source_id)
    except SourceMissingError:
        raise source_not_found(source_id) from None
    except SourceBusyError:
        raise ApiError(
            409, "SOURCE_BUSY", "The source is being processed; cancel that first.",
            details={"source_id": str(source_id)},
        ) from None  # fmt: skip
    except SourceNotRecycledError:
        raise ApiError(
            409, "SOURCE_NOT_RECYCLED", "Move the source to the recycle bin before deleting it.",
            details={"source_id": str(source_id)},
        ) from None  # fmt: skip
    if report.changed:
        backend.announce("source.updated", "source", str(source_id))
    if report.complete:
        return Response(status_code=204)
    backend.capabilities["recovery"] = "DEGRADED"  # visible in /readiness until the next start
    pending = DeletionPending(state=SourceState.DELETING, outstanding=report.outstanding)
    return JSONResponse(pending.model_dump(), status_code=202)


def recheck_if_missing(library: Library, backend: Backend, source_id: uuid.UUID) -> None:
    """On access: verify a `MISSING` original again before the source is treated as unavailable.
    Best effort: an unreadable file leaves the answer to the caller's own read (the caller has
    already checked that the source exists; Source rows are never deleted, only tombstoned). An
    original that came back is announced as `source.updated`."""
    try:
        recheck = recheck_original(
            library.session_factory, library.store, source_id, clock=backend.settings.clock
        )
    except (OriginalUnreadableError, OriginalUnverifiableError):
        return
    if recheck.recovered:
        backend.announce("source.updated", "source", str(source_id))


@router.get("/{source_id}")
def get_source(
    source_id: uuid.UUID, library: Library, backend: Annotated[Backend, Depends(get_backend)]
) -> SourceDetail:
    detail = library.unit_of_work.read(lambda session: _source_detail(session, source_id))
    if detail.availability != ArtifactState.MISSING:
        return detail
    recheck_if_missing(library, backend, source_id)  # (it may also learn a better reason)
    return library.unit_of_work.read(lambda session: _source_detail(session, source_id))


@router.post("/{source_id}/recheck")
def recheck(
    source_id: uuid.UUID, library: Library, backend: Annotated[Backend, Depends(get_backend)]
) -> SourceDetail:
    """Recheck File: verify a missing original again, where it was. A file that differs from the
    recorded one is not the original and the source stays missing (`availability_reason` says
    why). A repeat is harmless; an original that is not missing is left as it is."""
    library.unit_of_work.read(lambda session: require_media_source(session, source_id))
    try:
        result = recheck_original(
            library.session_factory, library.store, source_id, clock=backend.settings.clock
        )
    except OriginalUnverifiableError:
        raise ApiError(
            409, "SOURCE_FILE_UNVERIFIABLE",
            "This original has no recorded fingerprint, so a file in its place cannot be confirmed "
            "to be it. Import the file again instead.",
            details={"source_id": str(source_id)},
        ) from None  # fmt: skip
    except OriginalUnreadableError:
        raise ApiError(
            409, "SOURCE_FILE_UNREADABLE",
            "The file is there but could not be read. Close any program using it and try again.",
            details={"source_id": str(source_id)},
        ) from None  # fmt: skip
    if result.recovered:
        backend.announce("source.updated", "source", str(source_id))
    return library.unit_of_work.read(lambda session: _source_detail(session, source_id))


@router.post("/{source_id}/relink")
def relink(
    source_id: uuid.UUID,
    body: RelinkRequest,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
) -> SourceDetail:
    """Locate Original: point a missing referenced original at the file the user selected. The
    file must be the recorded media exactly (size and SHA-256); a matching name proves nothing, and
    different media is a replacement, which is refused (API section 59). Managed originals are not
    relinked: they are rechecked where the library keeps them."""

    def original(session: Session) -> Artifact:
        source = require_media_source(session, source_id)
        artifact = session.get(Artifact, source.original_artifact_id)
        assert artifact is not None  # a visible Source always has its original artifact row
        session.expunge(artifact)
        return artifact

    artifact = library.unit_of_work.read(original)
    if artifact.storage_mode != StorageMode.REFERENCED:
        raise ApiError(
            409, "SOURCE_NOT_REFERENCED",
            "Only a referenced original can be located; recheck a managed one instead.",
            details={"source_id": str(source_id)},
        )  # fmt: skip
    try:
        relink_referenced_artifact(
            library.session_factory, library.roots, artifact.id, Path(body.path),
            clock=backend.settings.clock,
        )  # fmt: skip
    except RelinkMismatchError:
        raise ApiError(
            409, "SOURCE_RELINK_MISMATCH",
            "That file is not the original: its contents differ from the file that was imported.",
            details={"source_id": str(source_id)},
        ) from None  # fmt: skip
    except ReferencedFileError:
        raise ApiError(400, "REFERENCED_FILE_INVALID", "The file cannot be referenced.") from None
    except ArtifactStateError:
        raise ApiError(
            409, "SOURCE_STATE_CONFLICT",
            "The original is not missing, so there is nothing to locate.",
            details={"source_id": str(source_id), "availability": artifact.state},
        ) from None  # fmt: skip
    except ArtifactStorageError:  # no recorded fingerprint: nothing to verify a candidate against
        raise ApiError(
            409, "SOURCE_RELINK_UNVERIFIABLE",
            "This original has no recorded fingerprint, so a located file cannot be verified.",
            details={"source_id": str(source_id)},
        ) from None  # fmt: skip
    backend.announce("source.updated", "source", str(source_id))
    return library.unit_of_work.read(lambda session: _source_detail(session, source_id))


def _available_original(library: Any, source_id: uuid.UUID) -> tuple[Source, Artifact]:
    """A visible image or video, and its original, which is there as far as is known."""

    def find(session: Session) -> tuple[Source, Artifact]:
        row = session.execute(
            select(Source, Artifact)
            .join(Artifact, Source.original_artifact_id == Artifact.id)
            .where(Source.id == source_id, Source.state.not_in(GONE))
        ).one_or_none()
        if row is None:
            raise source_not_found(source_id)
        session.expunge_all()  # plain, detached rows: nothing lazy is read after the session
        return row._tuple()

    source, artifact = library.unit_of_work.read(find)
    if artifact.state != ArtifactState.AVAILABLE:
        raise _original_missing(artifact.state)
    return source, artifact


def _original_missing(availability: str) -> ApiError:
    return ApiError(
        404, "SOURCE_FILE_MISSING", "The original file is not available.",
        details={"availability": availability},
    )  # fmt: skip


@router.post("/{source_id}/export")
def export_source(
    source_id: uuid.UUID,
    body: ExportRequest,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
) -> ExportResult:
    """Copy the original, as it was imported, into a folder the person picked. A file in the folder
    is never replaced; the library is not changed."""
    source, artifact = _available_original(library, source_id)
    folder = Path(body.folder)
    ours = (library.roots.library_root, library.roots.local_state_root)
    if not folder.is_dir() or any(is_within(folder, root) for root in ours):
        raise ApiError(400, "EXPORT_FOLDER_INVALID", "Photos cannot be copied to this folder.")
    try:
        copied = export_copy(
            _original_path(library, artifact),
            artifact.sha256,
            folder,
            file_name(artifact.original_filename or source.display_name),
            copy_id=backend.settings.new_id(),
        )
    except OriginalChangedError:
        raise _original_missing("MISSING") from None
    except OSError as error:
        raise ApiError(
            409, "EXPORT_FAILED", "The copy could not be written to this folder.",
            details={"reason": type(error).__name__},
        ) from None  # fmt: skip
    return ExportResult(file_name=copied.name, already_there=copied.already_there)


@router.get("/{source_id}/media", response_model=None)
def source_media(
    source_id: uuid.UUID,
    library: Library,
    limits: Limits,
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response:
    """The original, as it was imported, for a picture the window can show or a video it can play.
    A HEIC cannot be shown by the window, so it is answered as a full-size JPEG (upright, made for
    the request and never stored); the original bytes stay what an export copies."""
    _, artifact = _available_original(library, source_id)
    shown_as_jpeg = artifact.mime_type == MIME_TYPES["HEIC"]
    tag = f"{artifact.sha256.hex()}{'-jpeg' if shown_as_jpeg else ''}" if artifact.sha256 else None
    etag = None if tag is None else f'"{tag}"'
    headers = {"Cache-Control": "private, no-cache"}
    if etag is not None:
        headers["ETag"] = etag
        if if_none_match is not None and _matches(etag, if_none_match):
            return Response(status_code=304, headers=headers)
    if shown_as_jpeg:
        try:
            pixels = _image_pixels(library, artifact, limits, 0, 1, whole=True)
        except OSError:
            raise _original_missing("MISSING") from None
        picture = io.BytesIO()
        Image.fromarray(pixels, "RGB").save(picture, format="JPEG", quality=92)
        return Response(picture.getvalue(), media_type="image/jpeg", headers=headers)
    try:
        stream = _original_path(library, artifact).open("rb")
    except OSError:
        raise _original_missing("MISSING") from None
    return StreamingResponse(
        _chunks(stream),
        media_type=artifact.mime_type or "application/octet-stream",
        headers=headers,
    )


@router.get(
    "/{source_id}/preview",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
def source_preview(source_id: uuid.UUID, library: Library, limits: Limits) -> Response:
    """An image, small enough for a list of many. Like a face's picture it is made when asked for
    and never stored, so there is no second copy to keep in step or to delete."""
    source, artifact = _available_original(library, source_id)
    if source.kind != SourceKind.IMAGE:
        raise ApiError(404, "MEDIA_NOT_FOUND", "Only images have a preview.")
    longest = max(source.width or 0, source.height or 0)
    try:
        pixels = _image_pixels(library, artifact, limits, longest, PREVIEW_SIDE)
    except OSError:
        raise _original_missing("MISSING") from None
    return _small_jpeg(pixels, PREVIEW_SIDE)


@router.get(
    "/{source_id}/faces/{observation_id}/crop",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
def source_face_crop(
    source_id: uuid.UUID,
    observation_id: uuid.UUID,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
) -> Response:
    """A face, cut from its picture or from the video frame it was seen in. It is decoded when
    asked for and never stored, so forgetting a person or deleting the source leaves no copy (the
    picture itself stays in the library when a person in it is forgotten)."""

    def find(session: Session) -> tuple[Source, Artifact, Observation] | None:
        row = session.execute(
            select(Source, Artifact, Observation)
            .join(Artifact, Artifact.id == Source.original_artifact_id)
            .join(Observation, Observation.source_id == Source.id)
            .where(
                Source.id == source_id,
                Source.state.not_in(GONE),
                Artifact.state == ArtifactState.AVAILABLE,
                Observation.id == observation_id,
                Observation.state == ObservationState.ACTIVE,
            )
        ).one_or_none()
        session.expunge_all()  # plain, detached rows: nothing lazy is read after the session
        return None if row is None else row._tuple()

    found = library.unit_of_work.read(find)
    if found is None:
        raise _no_face_picture()
    source, artifact, face = found
    x, y, wide, high = face.bbox_x, face.bbox_y, face.bbox_width, face.bbox_height
    if source.kind == SourceKind.VIDEO:
        frame = _video_frame(library, source, artifact, face)
        crop, _ = crop_face(frame, Detection(0, 0, (x, y, x + wide, y + high), 1.0, None))
        return _small_jpeg(crop, FACE_SIDE)
    left, top = max(0.0, x - CROP_MARGIN * wide), max(0.0, y - CROP_MARGIN * high)
    right = min(1.0, x + (1 + CROP_MARGIN) * wide)
    bottom = min(1.0, y + (1 + CROP_MARGIN) * high)
    longest = max((right - left) * (source.width or 0), (bottom - top) * (source.height or 0))
    try:
        crop = _image_pixels(
            library,
            artifact,
            media_limits(backend),
            longest,
            FACE_SIDE,
            part=(left, top, right, bottom),
        )
    except OSError:
        raise _no_face_picture() from None
    return _small_jpeg(crop, FACE_SIDE)


def _image_pixels(
    library: Any,
    artifact: Artifact,
    limits: MediaLimits,
    longest: float,
    wanted: int,
    part: tuple[float, float, float, float] = (0, 0, 1, 1),
    whole: bool = False,
) -> NDArray[np.uint8]:
    """A part of an image, decoded no larger than it takes to show its longest side (`longest`
    pixels in the image; 0: not known) `wanted` pixels long; with `whole`, at its full size."""
    scale = 1.0 if whole else min(1.0, wanted / max(longest, wanted))
    with DECODING:
        with _original_path(library, artifact).open("rb") as stream:
            data = read_at_most(stream, limits.max_bytes)
        try:
            if len(data) > limits.max_bytes:  # (a file kept in place can have been replaced)
                raise CorruptImageError("more bytes than an image may have")
            return decode_image(
                data,
                max_pixels=limits.max_pixels,
                scale=scale,
                part=part,
                heic=heic_converter(library),
            ).pixels
        except ImageError:
            raise ApiError(422, "MEDIA_CORRUPT", "The image could not be read.") from None
        except MediaToolsMissingError as error:
            raise ApiError(
                503,
                "MEDIA_TOOLS_UNAVAILABLE",
                f"FFmpeg is unavailable, so HEIC photos cannot be shown. {error.advice}",
            ) from None


def _small_jpeg(pixels: NDArray[np.uint8], side: int) -> Response:
    image = Image.fromarray(pixels, "RGB")
    image.thumbnail((side, side), Image.Resampling.LANCZOS)  # (never made larger)
    picture = io.BytesIO()
    image.save(picture, format="JPEG", quality=85)
    return Response(
        picture.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"}
    )


def _video_frame(
    library: Any, source: Source, artifact: Artifact, face: Observation
) -> NDArray[np.uint8]:
    assert source.width is not None  # (a video import records its size)
    assert source.height is not None
    assert face.timestamp_ms is not None  # (as a video run does for each face)
    path = _original_path(library, artifact)
    if not path.is_file():
        raise _no_face_picture()
    try:
        frame = frame_at(
            media_tools(library.roots.local_state_root),
            path,
            width=source.width,
            height=source.height,
            timestamp_ms=face.timestamp_ms,
            max_side=VideoProcessing().max_side,
        )
    except MediaToolsMissingError as error:
        raise ApiError(
            503, "MEDIA_TOOLS_UNAVAILABLE", f"Video support is unavailable. {error.advice}"
        ) from None
    except CorruptVideoError:
        raise ApiError(422, "MEDIA_CORRUPT", "The video could not be read.") from None
    if frame is None:
        raise _no_face_picture()
    return frame.pixels


def _no_face_picture() -> ApiError:
    return ApiError(404, "MEDIA_NOT_FOUND", "The face picture could not be found.")


def _matches(etag: str, if_none_match: str) -> bool:
    """`If-None-Match` uses weak comparison (RFC 9110 section 13.1.2): `*` and `W/` forms match."""
    offered = [tag.strip().removeprefix("W/") for tag in if_none_match.split(",")]
    return "*" in offered or etag in offered


def _original_path(library: Any, artifact: Artifact) -> Path:
    if artifact.storage_mode == StorageMode.MANAGED:
        assert artifact.storage_key is not None  # a MANAGED artifact always has a key (CHECK)
        return library.store.roots.path_for(artifact.storage_key)  # type: ignore[no-any-return]
    assert artifact.external_path is not None  # a REFERENCED artifact always has a path (CHECK)
    return Path(artifact.external_path)


def _chunks(stream: BinaryIO) -> Iterator[bytes]:
    try:
        while chunk := stream.read(_CHUNK):
            yield chunk
    finally:
        stream.close()
