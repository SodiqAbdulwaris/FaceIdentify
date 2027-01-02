"""The API process's startup coordinator and lifespan (Architecture section 22; M4 W1).

FastAPI starts serving at once; the library is opened afterwards, in a worker thread, so the shell
can poll `/readiness` and see `INITIALIZING` instead of a refused connection while migrations and
recovery run. Opening the library (`open_library`) is the staged startup: lock, migrations, layout,
recovery, indexes. Nothing may claim work before it finishes; the scheduler (W2) is created only
after this reports the library open, so recovery and normal scheduling never race over a job.

`/readiness` says only what is true: the library capabilities come from the recovery report; the
scheduler is `NOT_CONFIGURED` unless processing was configured, then `READY` while its loop runs
(`DEGRADED` while its last look failed); the ML worker is `NOT_CONFIGURED` until it is wired. A
failure to open the library is `FAILED` with the exception's class name (never a path, never the
launch capability) and the process keeps answering, so the shell can show why. Leaving the
application stops the scheduler first (the call in flight finishes, nothing more is claimed), then
releases the library lock.
"""

import asyncio
import threading
import uuid
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import (
    AbstractAsyncContextManager,
    AbstractContextManager,
    asynccontextmanager,
    suppress,
)
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

import anyio.to_thread
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.app import BackendReadiness, create_app
from backend.api.events import EventHub
from backend.api.library_profile import LibraryProfile, claim_library_profile
from backend.api.scheduler import SchedulerService
from backend.app.cameras.capture import FrameSource
from backend.app.cameras.remembered import RememberedCameras
from backend.app.cameras.service import CameraService
from backend.app.cameras.session import CameraSessionExecutor, CameraSettings
from backend.app.lifecycle import OpenLibrary, open_library
from backend.app.memory.index_coordinator import RetryPolicy
from backend.app.processing.accept_run import AcceptProcessingRunUseCase
from backend.app.processing.execute_job import ExecuteProcessingJob, PerceptionPlanner
from backend.app.processing.models import ProcessingRun, ProcessingRunState
from backend.app.processing.runner import ProcessingRunner, RunOutcome, RunOutcomeKind
from backend.app.processing.scheduler import ProcessingScheduler
from backend.app.recovery.startup import StartupReport
from backend.app.runtime.model_download import ModelDownloads
from backend.app.runtime.worker_config import PerceptionPlan, plan_perception
from backend.app.sources.permanent_delete import DeletionReport, PermanentSourceDeletion
from backend.infrastructure.db.unit_of_work import TransactionRetry
from backend.infrastructure.media.camera import (
    PREVIEW_EVERY,
    CaptureDevice,
    FfmpegFrameSource,
    capture_command,
    device_input,
)
from backend.infrastructure.media.video import media_tools

NOT_CONFIGURED: Final = "NOT_CONFIGURED"
UNAVAILABLE: Final = "UNAVAILABLE"  # a capability the library needs cannot be provided here
# The capability values that make an open library DEGRADED (it still serves). Every other value
# (READY, NOT_STARTED for a worker that starts on first use, NOT_CONFIGURED, a provider's name)
# leaves it READY.
DEGRADING: Final = ("DEGRADED", UNAVAILABLE, "FAILED", "STOPPED")


class LifecycleState(StrEnum):
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"
    SHUTTING_DOWN = "SHUTTING_DOWN"


@dataclass(frozen=True)
class LibrarySettings:
    """Everything `open_library` needs. There are no defaults for the retry policies and the
    index catch-up limits: they are unmeasured thresholds, so the caller (the sidecar host) chooses
    them."""

    library_root: Path
    local_state_root: Path
    clock: Callable[[], datetime]
    new_id: Callable[[], uuid.UUID]
    retry: RetryPolicy
    transaction_retry: TransactionRetry
    index_batch: int
    max_index_passes: int
    lock_wait: float = 0  # seconds to wait for a process that is still closing the library


# Provisional (unmeasured) bounds on one imported image: the host's choice until they are measured.
PROVISIONAL_MAX_PIXELS: Final = 100_000_000
PROVISIONAL_MAX_BYTES: Final = 512 * 1024 * 1024
# A video is streamed, never held in memory, so its bound protects only the disk (M6 step 3).
PROVISIONAL_MAX_VIDEO_BYTES: Final = 64 * 1024**3


@dataclass(frozen=True)
class MediaLimits:
    """Bounds on one imported image (its bytes read, its pixels decoded). No defaults: both are
    measured choices, so the host chooses them. The video bound has one: it bounds no memory."""

    max_pixels: int
    max_bytes: int
    max_video_bytes: int = PROVISIONAL_MAX_VIDEO_BYTES


class ProcessingUnavailableError(Exception):
    """No processing request can be built (for example, no model is registered yet)."""


@dataclass(frozen=True)
class ProcessingSettings:
    """Turns on the scheduler loop. No defaults: the limits are unmeasured, so the host chooses
    them. `client_for` is the perception boundary (a fake until real weights are cleared, #69).
    `request_for` builds the `ProcessingRequestV1` a "process" command runs under (the
    development policy profile; raises `ProcessingUnavailableError` when it cannot)."""

    client_for: Callable[[PerceptionPlan], Any]
    request_for: Callable[[Session], dict[str, Any]]
    max_pixels: int
    recognition_k: int
    lease_for: timedelta
    idle_seconds: float
    owner: str
    # How a frozen selection becomes a plan (the real one reads installed packages).
    planner: PerceptionPlanner = plan_perception
    # Runs once the library has opened and recovery is done, before the scheduler starts (the
    # development profile registers its catalog here). A failure leaves the backend FAILED.
    # It may return capability updates for `/readiness` (the real profile reports `ml_worker`).
    prepare: Callable[[OpenLibrary], Mapping[str, str] | None] | None = None
    # Live capabilities merged into every `/readiness` answer (the real profile's worker state).
    capabilities: Callable[[], Mapping[str, str]] | None = None
    # Packages the library needs that are not installed here, for `/readiness` (best effort).
    dependencies: Callable[[], Sequence[str]] | None = None
    # The profile the library is opened as; a library of the other profile is refused (issue 137).
    profile: LibraryProfile = LibraryProfile.REAL
    # Runs at shutdown, after the scheduler has stopped (the real profile stops its workers).
    close: Callable[[], None] | None = None
    # Where camera frames come from; None: the device through the pinned ffmpeg (M7 step 5).
    open_camera: Callable[[CaptureDevice, CameraSettings], FrameSource] | None = None


def capabilities_from(report: StartupReport) -> dict[str, str]:
    """Readiness capabilities from what recovery found. `DEGRADED` means something recoverable is
    outstanding (a reconstructible index, a locked file); the library itself is usable."""
    artifacts, operations = report.artifacts, report.index_operations
    degraded = "DEGRADED"
    return {
        "database": "READY",  # migrations ran, or the library would not have opened
        "storage": degraded
        if artifacts.skipped
        or artifacts.staging_left
        or artifacts.delete_failed
        or report.workspaces.failed
        else "READY",
        "index": degraded
        if operations.unindexable
        or operations.leftover_files
        or operations.retrying
        or operations.failed
        else "READY",
        "recovery": degraded
        if report.erasure.outstanding_cleanup or report.packages.left or report.packages.invalid
        else "READY",
        "ml_worker": NOT_CONFIGURED,
        "scheduler": NOT_CONFIGURED,
    }


# Face searches in flight at once (see `Backend.face_search_slots`).
FACE_SEARCH_SLOTS = 3


@dataclass
class Backend:
    """What the API process owns: the library once opened, and the lifecycle around it."""

    settings: LibrarySettings
    processing: ProcessingSettings | None = None
    media_limits: MediaLimits | None = None
    state: LifecycleState = LifecycleState.INITIALIZING
    scheduler: SchedulerService | None = None
    # The video loop (M6 step 7): one heavy movie at a time, beside the loop for everything else.
    video_scheduler: SchedulerService | None = None
    _executors: list[ExecuteProcessingJob] = field(default_factory=list)
    # Configured cameras and their one running session (M7 step 5); None without processing.
    cameras: CameraService | None = None
    library: OpenLibrary | None = None
    failure: str | None = None
    capabilities: dict[str, str] = field(default_factory=dict)
    model_downloads: ModelDownloads = field(default_factory=ModelDownloads)
    # Permanent deletions a crash interrupted that startup carried on (finished or still owed).
    deletions: list[DeletionReport] = field(default_factory=list)
    # Set once startup has finished, whether it opened the library or failed. Thread-safe, so a
    # test can wait for it instead of sleeping.
    settled: threading.Event = field(default_factory=threading.Event)
    # Set when the application is closing: a library that is still waited for is given up.
    leaving: threading.Event = field(default_factory=threading.Event)
    # How many face searches may be in flight (reading, waiting or perceiving) at once: each can
    # hold a picture up to the size limit, so the memory they hold together is bounded too.
    face_search_slots: threading.BoundedSemaphore = field(
        default_factory=lambda: threading.BoundedSemaphore(FACE_SEARCH_SLOTS)
    )
    # Held for good once Search has got recognition ready (`warm_face_search`).
    face_search_warmed: threading.Lock = field(default_factory=threading.Lock)
    events: EventHub = field(init=False)
    _opened: AbstractContextManager[OpenLibrary] | None = None

    def __post_init__(self) -> None:
        self.events = EventHub(self.settings.clock, self.settings.new_id)

    def readiness(self) -> BackendReadiness:
        capabilities = dict(self.capabilities)
        if self.processing is not None and self.processing.capabilities is not None:
            capabilities.update(self.processing.capabilities())
        scheduler = self.scheduler
        if scheduler is not None:
            if not scheduler.running:
                capabilities["scheduler"] = "STOPPED"
            else:
                capabilities["scheduler"] = "DEGRADED" if scheduler.last_error else "READY"
        missing: tuple[str, ...] = ()
        if self.processing is not None and self.processing.dependencies is not None:
            missing = tuple(self.processing.dependencies())
        state = self.state
        if state in (LifecycleState.READY, LifecycleState.DEGRADED):
            # The rule applied when the library opened, on what is true now: models installed or
            # a policy chosen after the start make it READY; a capability lost later, DEGRADED.
            degraded = any(value in DEGRADING for value in capabilities.values())
            state = LifecycleState.DEGRADED if degraded else LifecycleState.READY
        return BackendReadiness(state.value, capabilities, self.failure, missing)

    def announce(
        self, type_: str, resource_type: str, resource_id: str, data: dict[str, Any] | None = None
    ) -> None:
        """Notify connected clients. Best effort by design: the change is already committed, so a
        failing notification must never fail the request or the work that made it."""
        with suppress(Exception):
            self.events.publish(type_, resource_type, resource_id, data)

    def announce_run(self, run_id: uuid.UUID, type_: str = "processing_run.updated") -> None:
        """Tell connected clients a run changed: its id, state and source (they refetch via REST).
        Safe from any thread; called only once the library is open (a route or the scheduler)."""
        library = self.library
        assert library is not None
        with suppress(Exception):
            state, source_id = library.unit_of_work.read(
                lambda session: session.execute(
                    select(ProcessingRun.state, ProcessingRun.source_id).where(
                        ProcessingRun.id == run_id
                    )
                ).one()
            )
            self.announce(
                type_, "processing_run", str(run_id), {"state": state, "source_id": str(source_id)}
            )

    def _announce_new_generation(self, run_id: uuid.UUID) -> None:
        """If the run is a reprocess run that is now accepted (`COMPLETED`), it replaced its
        source's result: the source changed (API 5.4). Best effort, like every announcement."""
        library = self.library
        assert library is not None
        with suppress(Exception):
            source_id = library.unit_of_work.read(
                lambda session: session.scalar(
                    select(ProcessingRun.source_id).where(
                        ProcessingRun.id == run_id,
                        ProcessingRun.supersedes_run_id.is_not(None),
                        ProcessingRun.state == ProcessingRunState.COMPLETED,
                    )
                )
            )
            if source_id is not None:
                self.announce("source.updated", "source", str(source_id))

    def wake_scheduler(self) -> None:
        """Ask the scheduler to look at the queue now (a job was queued). Safe from any thread."""
        for scheduler in (self.scheduler, self.video_scheduler):
            if scheduler is not None:
                scheduler.wake()

    async def _boot(self) -> None:
        """Open the library, and only then start the scheduler: recovery has finished, so the loop
        and recovery can never race over the same job or run."""
        await anyio.to_thread.run_sync(self._open)
        library, processing = self.library, self.processing
        if library is not None and processing is not None and self.state != LifecycleState.FAILED:
            self.scheduler = SchedulerService(
                self._run_once_for(library, processing, videos=False),
                idle_seconds=processing.idle_seconds,
            )
            self.video_scheduler = SchedulerService(
                self._run_once_for(library, processing, videos=True),
                idle_seconds=processing.idle_seconds,
            )
            self.scheduler.start()
            self.video_scheduler.start()
            self.cameras = self._camera_service(library, processing)
            # On the loop, not a thread: READY is already set, and a request let in here would find
            # the cameras incomplete. It is one short read, and a write only for a new library.
            self.cameras.carry_over()

    def _run_once_for(
        self, library: OpenLibrary, processing: ProcessingSettings, *, videos: bool
    ) -> Callable[[], RunOutcome]:
        settings, uow = self.settings, library.unit_of_work

        def wake_index() -> None:
            library.coordinator.apply_pending(limit=settings.index_batch)

        executor = ExecuteProcessingJob(
            uow,
            packages=library.packages,
            files=library.store,
            client_for=processing.client_for,
            global_index_for=library.coordinator.open_for_recognition,
            new_id=settings.new_id,
            clock=settings.clock,
            max_pixels=processing.max_pixels,
            recognition_k=processing.recognition_k,
            planner=processing.planner,
            video_tools=lambda: media_tools(library.roots.local_state_root),
        )
        self._executors.append(executor)
        runner = ProcessingRunner(
            uow,
            ProcessingScheduler(
                uow,
                new_id=settings.new_id,
                clock=settings.clock,
                lease_for=processing.lease_for,
                videos=videos,
            ),
            executor,
            AcceptProcessingRunUseCase(
                uow,
                new_id=settings.new_id,
                clock=settings.clock,
                wake_index=wake_index,
                # a reprocessed face that was forgotten is suppressed `ERASING`: erase it now
                erase=library.eraser.erase,
            ),
            owner=f"{processing.owner}-video" if videos else processing.owner,
            clock=settings.clock,
            on_started=self.announce_run,
        )

        def run_once() -> RunOutcome:
            # The index catches up before a job is claimed, so recognition never runs on an index
            # left behind by an earlier acceptance or a restart (M6 D8: a video accepts thousands).
            library.coordinator.drain(batch=settings.index_batch)
            outcome = runner.run_once()
            if outcome.kind is RunOutcomeKind.IDLE:
                executor.rest()
            if outcome.processing_run_id is not None:
                self.announce_run(outcome.processing_run_id)
                self._announce_new_generation(outcome.processing_run_id)
            return outcome

        return run_once

    def _camera_service(
        self, library: OpenLibrary, processing: ProcessingSettings
    ) -> CameraService:
        """Camera sessions share the worker (live class), the library and the frozen-request
        builder with processing; frames come from the pinned ffmpeg unless the host says otherwise
        (`ProcessingSettings.open_camera`, the development profile's scripted camera)."""
        settings, uow = self.settings, library.unit_of_work

        def wake_index() -> None:
            library.coordinator.apply_pending(limit=settings.index_batch)

        def executor() -> CameraSessionExecutor:
            return CameraSessionExecutor(
                uow,
                packages=library.packages,
                files=library.store,
                client_for=processing.client_for,
                global_index_for=library.coordinator.open_for_recognition,
                new_id=settings.new_id,
                clock=settings.clock,
                max_pixels=processing.max_pixels,
                recognition_k=processing.recognition_k,
                planner=processing.planner,
                accept=AcceptProcessingRunUseCase(
                    uow, new_id=settings.new_id, clock=settings.clock
                ),
                wake_index=wake_index,
            )

        def ffmpeg_camera(device: CaptureDevice, camera: CameraSettings) -> FrameSource:
            tools = media_tools(library.roots.local_state_root)
            return FfmpegFrameSource(
                capture_command(
                    tools,
                    device_input(device),
                    rate=camera.sample_fps * PREVIEW_EVERY,
                    max_side=camera.max_side,
                ),
                max_pixels=camera.max_side**2,
                tools=tools,
                every=PREVIEW_EVERY,
            )

        def announce(type_: str, camera_id: uuid.UUID, data: dict[str, Any]) -> None:
            self.announce(type_, "camera", str(camera_id), data)

        return CameraService(
            uow,
            new_id=settings.new_id,
            clock=settings.clock,
            executor=executor,
            request_for=processing.request_for,
            open_source=processing.open_camera or ffmpeg_camera,
            remembered=RememberedCameras(library.roots.local_state_root),
            announce=announce,
        )

    async def _shutdown(self) -> None:
        self.state = LifecycleState.SHUTTING_DOWN
        await self.model_downloads.close()
        try:
            try:
                if self.cameras is not None:  # (records the open encounters, then ends)
                    await anyio.to_thread.run_sync(self.cameras.close)
                for executor in self._executors:
                    executor.leave()
                for scheduler in (self.scheduler, self.video_scheduler):
                    if scheduler is not None:
                        await scheduler.stop()
                for executor in self._executors:
                    await anyio.to_thread.run_sync(executor.close)
            finally:  # the workers stop whatever the drain did
                if self.processing is not None and self.processing.close is not None:
                    await anyio.to_thread.run_sync(self.processing.close)  # blocking
        finally:  # the library lock is released whatever the workers did
            await anyio.to_thread.run_sync(self._close)

    def _open(self) -> None:
        """Open the library (blocking: migrations and recovery). Runs in a worker thread."""
        settings = self.settings
        try:
            opened = open_library(
                library_root=settings.library_root,
                local_state_root=settings.local_state_root,
                clock=settings.clock,
                new_id=settings.new_id,
                retry=settings.retry,
                transaction_retry=settings.transaction_retry,
                index_batch=settings.index_batch,
                max_index_passes=settings.max_index_passes,
                lock_wait=settings.lock_wait,
                stop=self.leaving,
            )
            library = opened.__enter__()
        except Exception as error:  # noqa: BLE001 - any failure is FAILED, reported by class name
            self.failure = type(error).__name__
            self.state = LifecycleState.FAILED
        else:
            self._opened = opened  # recorded first: shutdown closes it whatever happens next
            self.library = library
            try:
                profile = self.processing.profile if self.processing else LibraryProfile.REAL
                claim_library_profile(library, profile, settings.clock)
                self.capabilities = capabilities_from(library.startup)
                # A deletion a crash interrupted finishes now, before any request sees it.
                self.deletions = PermanentSourceDeletion(
                    library.session_factory, library.unit_of_work, library.eraser,
                    library.store, clock=settings.clock, new_id=settings.new_id,
                ).resume()  # fmt: skip
                if not all(report.complete for report in self.deletions):
                    self.capabilities["recovery"] = "DEGRADED"  # owed work, retried next start
                if self.processing is not None and self.processing.prepare is not None:
                    self.capabilities.update(self.processing.prepare(library) or {})
            except Exception as error:  # noqa: BLE001 - an unreadable report or a profile that
                # cannot register itself is FAILED, not a crash
                self.failure = type(error).__name__
                self.state = LifecycleState.FAILED
            else:
                degraded = any(value in DEGRADING for value in self.capabilities.values())
                self.state = LifecycleState.DEGRADED if degraded else LifecycleState.READY
        finally:
            self.settled.set()

    def _close(self) -> None:
        opened, self._opened, self.library = self._opened, None, None
        if opened is not None:
            opened.__exit__(None, None, None)  # disposes the engine, then releases the lock


def backend_lifespan(backend: Backend) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.backend = backend
        starting = asyncio.create_task(backend._boot())
        try:
            yield
        finally:
            backend.leaving.set()  # (a wait for the library's lock ends)
            await starting  # a blocking open cannot be interrupted: let it finish, then undo it
            await backend._shutdown()

    return lifespan


def create_backend_app(
    launch_token: str,
    settings: LibrarySettings,
    processing: ProcessingSettings | None = None,
    media_limits: MediaLimits | None = None,
    allowed_origins: tuple[str, ...] = (),
) -> FastAPI:
    """The authenticated application whose lifespan opens the library (and, when `processing` is
    given, then starts the scheduler), whose `/readiness` reports the real lifecycle, and which
    serves the versioned API."""
    backend = Backend(settings, processing, media_limits)
    from backend.api.routes import api_router  # (here: the routes import this module's types)

    app = create_app(
        launch_token,
        readiness=backend.readiness,
        lifespan=backend_lifespan(backend),
        events=backend.events,
        allowed_origins=allowed_origins,
    )
    app.include_router(api_router)
    return app
