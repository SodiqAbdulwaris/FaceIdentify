"""Processing: request processing of a source, read processing runs, retry one (API sections 5.3
and 6; M4 W3.3).

* `POST /sources/{id}/process` is asynchronous: it commits a snapshot, a run and a queued job
  atomically, wakes the scheduler, and answers `202` with the run (and its job) to track. The
  request it runs under comes from the host's development policy profile
  (`ProcessingSettings.request_for`), never from the client. A source that already has a result
  is `409 SOURCE_ALREADY_PROCESSED`: it is reprocessed instead.
* `POST /sources/{id}/reprocess` (API 5.4, persistence 12.1) does the same for a source that has a
  result: the new run names the generation it will replace (`supersedes_run_id`), and until it is
  accepted the current result stays what every view shows. `409 SOURCE_STATE_CONFLICT` when the
  source has no result or cannot be processed, `409 SOURCE_BUSY` while a run of it is in flight.
* A run is read with its job: the job is what is scheduled, the run is the logical history.
  `failure_code` is shown; failure detail text stays in the database.
* `POST /processing-runs/{id}/cancel` cancels a queued run at once and asks a running one to stop
  (`CancelProcessingUseCase`); a repeat is harmless; a run being made authoritative or already over
  is refused.
* `GET /processing/batch` counts every visible, available picture by how far processing has got
  (not one page of the list); `POST /processing/batch/stop` cancels the picture runs still queued
  (a picture in hand ends by itself); `POST /processing/batch/start` ("Process all") queues the
  pictures never processed, stopped or failed, none twice. Videos are never started in a batch.
* `POST /processing-runs/{id}/retry` queues a new attempt for a failed, interrupted or
  not-resumable run (a new job and run, linked; the old attempt is left as it ended).
"""

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import Select, exists, func, select
from sqlalchemy.orm import Session, aliased

from backend.api.dependencies import Library, get_backend
from backend.api.errors import ApiError
from backend.api.pagination import (
    Page,
    PageQuery,
    created_cursor,
    created_key,
    older_than,
    paginate,
)
from backend.api.routes.memory import person_references
from backend.api.routes.sources import gone_sources, recheck_if_missing, require_visible_source
from backend.api.startup import Backend, ProcessingSettings, ProcessingUnavailableError
from backend.app.identities.models import Evidence, EvidenceKind, Identity, IdentityState
from backend.app.jobs.models import SOURCE_JOB_TYPES, Job, JobPriority
from backend.app.jobs.repository import JobRepository
from backend.app.processing.cancel import (
    CancelError,
    CancelOutcome,
    CancelProcessingUseCase,
    RunNotFoundError,
)
from backend.app.processing.configuration import UNCALIBRATED
from backend.app.processing.execute_job import snapshot_runnable
from backend.app.processing.models import (
    ProcessingConfigurationSnapshot,
    ProcessingRun,
    ProcessingRunState,
)
from backend.app.processing.process_source import (
    ProcessSourceError,
    ProcessSourceUseCase,
    ScheduledProcessing,
    SourceAlreadyProcessedError,
    SourceBusyError,
)
from backend.app.processing.retry import RetryProcessingUseCase
from backend.app.recognition.reasoner import MAX_SIMILARITY
from backend.app.sources.lifecycle import IN_FLIGHT
from backend.app.sources.models import Artifact, ArtifactState, Source, SourceKind, SourceState

router = APIRouter(tags=["processing"])


class Progress(BaseModel):
    completed: int
    total: int | None


class JobBrief(BaseModel):
    id: str
    state: str
    priority: str
    attempt_number: int
    progress: Progress | None


class PolicyProvenance(BaseModel):
    """What the run's frozen configuration says about its decision policy, so a screen can tell
    the user when results come from an uncalibrated, non-release policy (plan decision 1)."""

    calibration_mode: str
    decision_policy_version: str | None
    calibrated: bool
    # False when the frozen policy cannot match a face to an existing identity (threshold above 1).
    automatic_matching: bool


class ReprocessReview(BaseModel):
    """A human decision that reprocessing could not carry over (identity model 60.1): the identity
    it was about, who that is if named, and why (`NO_CORRESPONDENCE`, `AMBIGUOUS`,
    `SPACE_CHANGED`, `MISSING_VECTOR`)."""

    id: str
    identity_id: str
    person: str | None
    reason: str
    processing_run_id: str
    created_at: datetime


class ReprocessReviews(BaseModel):
    items: list[ReprocessReview]


class ProcessingRunDetail(BaseModel):
    id: str
    source_id: str
    state: str
    parent_run_id: str | None  # retry lineage
    supersedes_run_id: str | None  # reprocessing: the generation this run replaces once accepted
    requested_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    failed_at: datetime | None
    failure_code: str | None
    policy: PolicyProvenance
    job: JobBrief | None


def processing_settings(backend: Annotated[Backend, Depends(get_backend)]) -> ProcessingSettings:
    if backend.processing is None:
        raise ApiError(503, "PROCESSING_UNAVAILABLE", "Processing is not configured.")
    return backend.processing


def run_not_found(run_id: uuid.UUID) -> ApiError:
    return ApiError(
        404, "RUN_NOT_FOUND", "The requested processing run could not be found.",
        details={"run_id": str(run_id)},
    )  # fmt: skip


# --- shaping --------------------------------------------------------------------------------


def job_brief(job: Job) -> JobBrief:
    progress = (
        None
        if job.progress_completed is None
        else Progress(completed=job.progress_completed, total=job.progress_total)
    )
    return JobBrief(
        id=str(job.id),
        state=job.state,
        priority=job.priority,
        attempt_number=job.attempt_number,
        progress=progress,
    )


def _policy(frozen: dict[str, Any]) -> PolicyProvenance:
    mode = frozen["calibration"]["mode"]
    return PolicyProvenance(
        calibration_mode=mode,
        decision_policy_version=frozen["decision_policy"].get("version"),
        calibrated=mode != UNCALIBRATED,
        automatic_matching=frozen["decision_policy"]["match_threshold"] <= MAX_SIMILARITY,
    )


def _details(session: Session, runs: list[ProcessingRun]) -> list[ProcessingRunDetail]:
    """Each run with its current source-processing job: its newest attempt (a run has one, or
    more when a video run is resumed by a retry, M6 D10)."""
    jobs: dict[uuid.UUID, Job] = {}
    for job in session.scalars(
        select(Job)
        .where(Job.processing_run_id.in_([run.id for run in runs]), Job.type.in_(SOURCE_JOB_TYPES))
        .order_by(Job.attempt_number)  # (the newest attempt is kept: it comes last)
    ):
        assert job.processing_run_id is not None  # selected by it
        jobs[job.processing_run_id] = job
    snapshots = {
        s.id: s.canonical_json
        for s in session.scalars(
            select(ProcessingConfigurationSnapshot).where(
                ProcessingConfigurationSnapshot.id.in_(
                    [run.configuration_snapshot_id for run in runs]
                )
            )
        )
    }
    return [
        ProcessingRunDetail(
            id=str(run.id),
            source_id=str(run.source_id),
            state=run.state,
            parent_run_id=None if run.parent_run_id is None else str(run.parent_run_id),
            supersedes_run_id=None if run.supersedes_run_id is None else str(run.supersedes_run_id),
            requested_at=run.requested_at,
            started_at=run.started_at,
            completed_at=run.completed_at,
            failed_at=run.failed_at,
            failure_code=run.failure_code,
            policy=_policy(snapshots[run.configuration_snapshot_id]),
            job=None if run.id not in jobs else job_brief(jobs[run.id]),
        )
        for run in runs
    ]


def gone_runs() -> Select[tuple[uuid.UUID]]:
    """The ids of runs whose Source is being or was deleted: no route serves them."""
    return select(ProcessingRun.id).where(ProcessingRun.source_id.in_(gone_sources()))


def visible_run(session: Session, run_id: uuid.UUID) -> ProcessingRun:
    """The run, or `404 RUN_NOT_FOUND` if it is unknown or its Source is being or was deleted."""
    run = session.get(ProcessingRun, run_id, populate_existing=True)
    if run is None or session.scalar(
        select(gone_runs().where(ProcessingRun.id == run_id).exists())
    ):
        raise run_not_found(run_id)
    return run


def run_detail(session: Session, run_id: uuid.UUID) -> ProcessingRunDetail:
    return _details(session, [visible_run(session, run_id)])[0]


def _require_source(session: Session, source_id: uuid.UUID) -> None:
    require_visible_source(session, source_id)


def _still_there(library: Library, check: Callable[[Session], object]) -> None:
    """A command was refused: if what it was about was deleted in the meantime (after the check
    that let it start), the honest answer is the same `404` as before, not the refusal."""
    library.unit_of_work.read(check)


# --- routes ---------------------------------------------------------------------------------


def _schedule(
    library: Library, backend: Backend, source_id: uuid.UUID, *, reprocess: bool
) -> ProcessingRunDetail:
    """Shared by `process` and `reprocess`: check the source, resolve the host's request, commit
    the run and its job, announce it, and show it."""
    library.unit_of_work.read(lambda session: _require_source(session, source_id))
    recheck_if_missing(library, backend, source_id)  # a missing original is verified on use (#179)
    settings = processing_settings(backend)  # (after the Source: a gone one is 404, not 503)
    try:
        request = library.unit_of_work.read(settings.request_for)
    except ProcessingUnavailableError:
        raise ApiError(
            503, "PROCESSING_UNAVAILABLE", "No processing configuration is available."
        ) from None
    use_case = ProcessSourceUseCase(
        library.unit_of_work,
        new_id=backend.settings.new_id,
        clock=backend.settings.clock,
        wake_scheduler=backend.wake_scheduler,
    )
    command = use_case.reprocess if reprocess else use_case.process
    try:
        scheduled: ScheduledProcessing = command(
            source_id,
            processing_request=request,
            priority=JobPriority.INTERACTIVE,
            created_by_user_action=None,
        )
    except ProcessSourceError as error:
        _still_there(library, lambda session: _require_source(session, source_id))
        details = {"reason": str(error)}
        if isinstance(error, SourceAlreadyProcessedError):
            raise ApiError(
                409, "SOURCE_ALREADY_PROCESSED",
                "The source already has a result; reprocess it instead.", details=details,
            ) from None  # fmt: skip
        if isinstance(error, SourceBusyError):
            raise ApiError(
                409, "SOURCE_BUSY", "The source is being processed; cancel that first.",
                details=details,
            ) from None  # fmt: skip
        if reprocess:
            raise ApiError(
                409, "SOURCE_STATE_CONFLICT", "The source cannot be reprocessed now.",
                details=details,
            ) from None  # fmt: skip
        raise ApiError(
            409, "SOURCE_NOT_PROCESSABLE", "The source cannot be processed now.", details=details
        ) from None
    backend.announce_run(scheduled.processing_run_id, "processing_run.created")
    return library.unit_of_work.read(
        lambda session: run_detail(session, scheduled.processing_run_id)
    )


@router.post("/sources/{source_id}/process", status_code=202)
def process_source(
    source_id: uuid.UUID,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
) -> ProcessingRunDetail:
    return _schedule(library, backend, source_id, reprocess=False)


@router.get("/sources/{source_id}/reprocess-reviews")
def reprocess_reviews(source_id: uuid.UUID, library: Library) -> ReprocessReviews:
    """The source's open review items: `REPROCESS_REVIEW_REQUIRED` evidence (persistence 10)
    whose identity is still `ACTIVE` and has had no correction since, newest first."""

    def read(session: Session) -> ReprocessReviews:
        _require_source(session, source_id)
        later = aliased(Evidence)
        resolved = exists().where(
            later.kind == EvidenceKind.USER_CORRECTION,
            later.subject_identity_id == Evidence.subject_identity_id,
            later.created_at > Evidence.created_at,
        )
        rows = session.execute(
            select(Evidence, Identity)
            .join(Identity, Identity.id == Evidence.subject_identity_id)
            .where(
                Evidence.source_id == source_id,
                Evidence.kind == EvidenceKind.REPROCESS_REVIEW_REQUIRED,
                Identity.state == IdentityState.ACTIVE,
                ~resolved,
            )
            .order_by(Evidence.created_at.desc(), Evidence.id.desc())
        ).tuples().all()  # fmt: skip
        names = person_references(session, [identity.id for _evidence, identity in rows])
        return ReprocessReviews(
            items=[
                ReprocessReview(
                    id=str(evidence.id),
                    identity_id=str(identity.id),
                    person=None if identity.id not in names else names[identity.id].display_name,
                    reason=str(evidence.payload_json["reason"]),
                    processing_run_id=str(evidence.processing_run_id),
                    created_at=evidence.created_at,
                )
                for evidence, identity in rows
            ]
        )

    return library.unit_of_work.read(read)


@router.post("/sources/{source_id}/reprocess", status_code=202)
def reprocess_source(
    source_id: uuid.UUID,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
) -> ProcessingRunDetail:
    """Reprocess a source that has a result (API 5.4). The current result stays current until the
    new run is accepted; then the source emits `source.updated`."""
    return _schedule(library, backend, source_id, reprocess=True)


def _listing(
    library: Library,
    page: PageQuery,
    *,
    source_id: uuid.UUID | None,
    state: ProcessingRunState | None,
    of_a_visible_source: bool = False,
) -> Page[ProcessingRunDetail]:
    context = f"runs:{source_id}:{state}"
    after = created_cursor(page.cursor, context)

    def read(session: Session) -> Page[ProcessingRunDetail]:
        if of_a_visible_source and source_id is not None:
            _require_source(session, source_id)  # (same snapshot as the runs below)
        query = select(ProcessingRun).where(ProcessingRun.source_id.not_in(gone_sources()))
        if source_id is not None:
            query = query.where(ProcessingRun.source_id == source_id)
        if state is not None:
            query = query.where(ProcessingRun.state == state)
        if after is not None:
            query = query.where(older_than(ProcessingRun.created_at, ProcessingRun.id, after))
        runs = list(
            session.scalars(
                query.order_by(ProcessingRun.created_at.desc(), ProcessingRun.id.desc())
                .limit(page.limit + 1)
                .execution_options(populate_existing=True)
            )
        )
        details = {d.id: d for d in _details(session, runs)}
        return paginate(
            runs,
            page.limit,
            context=context,
            key=lambda run: created_key(run.created_at, run.id),
            item=lambda run: details[str(run.id)],
        )

    return library.unit_of_work.read(read)


@router.get("/processing-runs")
def list_runs(
    library: Library,
    page: PageQuery,
    source_id: Annotated[uuid.UUID | None, Query()] = None,
    state: Annotated[ProcessingRunState | None, Query()] = None,
) -> Page[ProcessingRunDetail]:
    return _listing(library, page, source_id=source_id, state=state)


@router.get("/sources/{source_id}/processing-runs")
def list_source_runs(
    source_id: uuid.UUID, library: Library, page: PageQuery
) -> Page[ProcessingRunDetail]:
    return _listing(library, page, source_id=source_id, state=None, of_a_visible_source=True)


@router.get("/processing-runs/{run_id}")
def get_run(run_id: uuid.UUID, library: Library) -> ProcessingRunDetail:
    return library.unit_of_work.read(lambda session: run_detail(session, run_id))


def cancel_command(
    library: Library, backend: Backend, run_id: uuid.UUID, *, job_id: uuid.UUID | None = None
) -> ProcessingRunDetail:
    """Shared by the run and job cancel routes: write the request, then show the run. Through a
    job, only the run's current attempt is cancelled."""
    library.unit_of_work.read(lambda session: visible_run(session, run_id))
    try:
        result = CancelProcessingUseCase(library.unit_of_work, clock=backend.settings.clock).cancel(
            run_id, job_id=job_id
        )
    except RunNotFoundError:
        raise run_not_found(run_id) from None
    except CancelError as error:
        _still_there(library, lambda session: visible_run(session, run_id))
        raise ApiError(
            409, "RUN_NOT_CANCELLABLE", "The processing run cannot be cancelled now.",
            details={"reason": str(error)},
        ) from None  # fmt: skip
    if result.outcome != CancelOutcome.ALREADY:  # a repeat changed nothing: nothing to announce
        backend.announce_run(result.run_id)
    return library.unit_of_work.read(lambda session: run_detail(session, result.run_id))


@router.post("/processing-runs/{run_id}/cancel", status_code=202)
def cancel_run(
    run_id: uuid.UUID, library: Library, backend: Annotated[Backend, Depends(get_backend)]
) -> ProcessingRunDetail:
    return cancel_command(library, backend, run_id)


@router.post("/processing-runs/{run_id}/retry", status_code=202)
def retry_run(
    run_id: uuid.UUID, library: Library, backend: Annotated[Backend, Depends(get_backend)]
) -> ProcessingRunDetail:
    def find_job(session: Session) -> tuple[uuid.UUID, uuid.UUID | None]:
        run = visible_run(session, run_id)
        job = JobRepository(session).current_for_run(run_id)  # (a resumed video run has two)
        return run.source_id, None if job is None or job.type not in SOURCE_JOB_TYPES else job.id

    source_id, job_id = library.unit_of_work.read(find_job)
    recheck_if_missing(library, backend, source_id)  # a missing original is verified on use (#179)
    try:
        if job_id is None:
            raise ProcessSourceError(f"run {run_id} has no processing job")
        scheduled = RetryProcessingUseCase(
            library.unit_of_work,
            new_id=backend.settings.new_id,
            clock=backend.settings.clock,
            wake_scheduler=backend.wake_scheduler,
            runnable=(lambda _session, _run: True)
            if backend.processing is None
            else snapshot_runnable(library.packages, backend.processing.planner),
        ).retry(job_id)
    except ProcessSourceError as error:
        _still_there(library, lambda session: visible_run(session, run_id))
        raise ApiError(
            409, "RUN_NOT_RETRYABLE", "The processing run cannot be retried.",
            details={"reason": str(error)},
        ) from None  # fmt: skip
    backend.announce_run(scheduled.processing_run_id, "processing_run.created")
    return library.unit_of_work.read(
        lambda session: run_detail(session, scheduled.processing_run_id)
    )


# --- the library batch ----------------------------------------------------------------------

_FAILED = (
    ProcessingRunState.FAILED,
    ProcessingRunState.INTERRUPTED,
    ProcessingRunState.NOT_RESUMABLE,
)


# Stop and Process all each look at the queue and then change it, so they take turns: a Stop that
# comes while Process all is queueing waits, then cancels what it queued.
_batch_turn = threading.Lock()
# Stop does not wait for its turn to end a Process all that is part way through: it counts here,
# and Process all looks before each picture.
_stops = 0
_stops_lock = threading.Lock()


class BatchProgress(BaseModel):
    """The pictures whose newest run was requested after `since`: this batch, whatever the library
    held before. A stopped or recycled picture is not in it."""

    total: int
    done: int
    failed: int
    active: int


class BatchCounts(BaseModel):
    """Every visible picture whose original is there, by its newest run: `done`, `active` (queued
    or being processed), `failed`, and `waiting` (never processed, or stopped). `as_of` is the
    server's time of the reading: a screen that sees nothing active keeps it as the `since` of the
    next batch. `batch` is set when `since` was asked for."""

    pictures: int
    videos: int  # in the library with their original there (in none of the other numbers)
    done: int
    active: int
    failed: int
    waiting: int
    as_of: datetime
    batch: BatchProgress | None


# A visible picture: not a video or camera, not recycled or deleted, its original there.
_PICTURE = (
    Source.kind == SourceKind.IMAGE,
    Source.state == SourceState.ACTIVE,
    Artifact.state == ArtifactState.AVAILABLE,
)


def _queued_picture_runs() -> Select[tuple[uuid.UUID]]:
    """The runs of pictures still queued: asked of the database as a join, not with the id of
    every picture (SQLite refuses a query with tens of thousands of values)."""
    return (
        select(ProcessingRun.id)
        .join(Source, Source.id == ProcessingRun.source_id)
        .join(Artifact, Artifact.id == Source.original_artifact_id)
        .where(*_PICTURE, ProcessingRun.state == ProcessingRunState.PENDING)
    )


def _pictures(session: Session) -> list[tuple[uuid.UUID, str | None, bool, datetime | None]]:
    """Each picture's id, its newest run's state (None: never processed), whether it has a result
    and when that run was requested, oldest first. A recycled, deleted or missing picture, a video
    and a camera are not in it."""

    def newest(column: Any) -> Any:
        return (
            select(column)
            .where(ProcessingRun.source_id == Source.id)
            .order_by(ProcessingRun.created_at.desc(), ProcessingRun.id.desc())
            .limit(1)
            .scalar_subquery()
        )

    rows = session.execute(
        select(
            Source.id,
            newest(ProcessingRun.state),
            Source.current_processing_run_id.is_not(None),
            newest(ProcessingRun.requested_at),
        )
        .join(Artifact, Artifact.id == Source.original_artifact_id)
        .where(*_PICTURE)
        .order_by(Source.created_at, Source.id)
    )
    return [(id_, state, has_result, at) for id_, state, has_result, at in rows]


def _settled(state: str | None, has_result: bool) -> str | None:
    """A picture with a result whose newest run was stopped (a re-check) is still done."""
    return (
        ProcessingRunState.COMPLETED
        if state == ProcessingRunState.CANCELLED and has_result
        else state
    )


def _is_leftover(state: str | None, has_result: bool) -> bool:
    """Never processed, stopped, or failed: what Process all queues."""
    settled = _settled(state, has_result)
    return settled is None or settled == ProcessingRunState.CANCELLED or settled in _FAILED


def _counts(session: Session, as_of: datetime, since: datetime | None) -> BatchCounts:
    pictures = _pictures(session)
    states = [_settled(state, result) for _id, state, result, _at in pictures]
    videos = session.scalars(
        select(func.count())
        .select_from(Source)
        .join(Artifact, Artifact.id == Source.original_artifact_id)
        .where(
            Source.kind == SourceKind.VIDEO,
            Source.state == SourceState.ACTIVE,
            Artifact.state == ArtifactState.AVAILABLE,
        )
    ).one()
    batch = (
        None
        if since is None
        else [state for _id, state, _result, at in pictures if at is not None and at > since]
    )
    return BatchCounts(
        pictures=len(states),
        videos=videos,
        done=states.count(ProcessingRunState.COMPLETED),
        active=sum(state in IN_FLIGHT for state in states),
        failed=sum(state in _FAILED for state in states),
        waiting=sum(state is None or state == ProcessingRunState.CANCELLED for state in states),
        as_of=as_of,
        batch=None
        if batch is None
        else BatchProgress(
            done=batch.count(ProcessingRunState.COMPLETED),
            failed=sum(state in _FAILED for state in batch),
            active=sum(state in IN_FLIGHT for state in batch),
            total=sum(state != ProcessingRunState.CANCELLED for state in batch),
        ),
    )


def _read_counts(library: Library, backend: Backend, since: datetime | None = None) -> BatchCounts:
    if since is not None and since.tzinfo is None:
        since = since.replace(tzinfo=UTC)  # (a time with no zone is UTC, as all times are)
    as_of = backend.settings.clock()  # (before the read: a run queued after it is after `as_of`)
    return library.unit_of_work.read(lambda session: _counts(session, as_of, since))


@router.get("/processing/batch")
def batch_counts(
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
    since: Annotated[datetime | None, Query()] = None,
) -> BatchCounts:
    return _read_counts(library, backend, since)


@router.post("/processing/batch/stop", status_code=202)
def stop_batch(library: Library, backend: Annotated[Backend, Depends(get_backend)]) -> BatchCounts:
    """Cancel every picture run still queued. A run already started is left to end by itself, so
    nothing is cut off half way and finished results stay. A repeat is harmless."""

    global _stops
    with _stops_lock:
        _stops += 1  # (a Process all part way through ends at its next picture)
    cancel = CancelProcessingUseCase(library.unit_of_work, clock=backend.settings.clock)
    with _batch_turn:
        for run_id in cancel.cancel_queued(
            list(
                library.unit_of_work.read(
                    lambda session: session.scalars(_queued_picture_runs()).all()
                )
            )
        ):
            backend.announce_run(run_id)
    return _read_counts(library, backend)


@router.post("/processing/batch/start", status_code=202)
def start_batch(library: Library, backend: Annotated[Backend, Depends(get_backend)]) -> BatchCounts:
    """Process all: queue the pictures never processed, stopped or failed. One already queued or
    running is left alone, so a repeat queues nothing twice."""
    # (counted as the request arrives: a Stop that comes after it, even while it waits, ends it)
    begun = _stops
    with _batch_turn:  # (read inside: a second request sees what the first queued)
        leftovers = [
            (id_, has_result)
            for id_, state, has_result, _at in library.unit_of_work.read(_pictures)
            if _is_leftover(state, has_result)
        ]
        for source_id, has_result in leftovers:
            if _stops != begun:  # Stop was pressed: the pictures not yet reached are not queued
                break
            try:
                _schedule(library, backend, source_id, reprocess=has_result)
            except ApiError as refused:
                # 404 and 409: it was deleted or changed since it was read; 503: no models
                if refused.status_code not in (404, 409):
                    raise
    return _read_counts(library, backend)
