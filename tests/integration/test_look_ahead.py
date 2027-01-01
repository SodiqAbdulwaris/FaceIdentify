"""The faces of the next queued images are found before their turn; everything else waits for it."""

import threading
import uuid
from concurrent.futures import Future
from dataclasses import replace
from typing import Any

import pytest
from sqlalchemy.orm import Session

from backend.app.jobs.models import Job
from backend.app.processing.execute_job import (
    AHEAD,
    ExecuteProcessingJob,
    ProcessingExecutionError,
    _Next,
    _Seen,
)
from backend.app.processing.scheduler import StartedProcessingJob
from backend.app.sources.models import Artifact, Source
from backend.ml.supervisor.lease import RequestCancelledError, WorkerLease
from backend.ml.supervisor.supervisor import WorkerFailedError
from tests.fixtures.pipeline import Pipeline


def queue(pipeline: Pipeline, images: int) -> list[uuid.UUID]:
    sources = []
    for _ in range(images):
        sources.append(pipeline.import_image())
        pipeline.enqueue(sources[-1])
        pipeline.clock.advance(seconds=1)  # type: ignore[attr-defined]
    return sources


def claim(pipeline: Pipeline) -> StartedProcessingJob:
    started = pipeline.scheduler().claim_source_job("test")
    assert started is not None
    return started


def finish(executor: ExecuteProcessingJob) -> None:
    for future in executor._ahead.values():
        future.exception()  # (waits)


def test_the_next_images_are_seen_once_and_only_as_many_as_allowed(pipeline: Pipeline) -> None:
    queue(pipeline, AHEAD + 2)
    executor = pipeline.executor()

    first = executor.execute(claim(pipeline))
    finish(executor)

    assert len(first.observation_ids) == 1
    assert pipeline.perception.calls == 2 * (1 + AHEAD)  # (detect and represent)
    for _ in range(AHEAD + 1):
        assert len(executor.execute(claim(pipeline)).observation_ids) == 1
    finish(executor)
    assert pipeline.perception.calls == 2 * (AHEAD + 2)  # each image once, never again
    assert executor._ahead == {}
    executor.close()


def test_a_failure_ahead_of_time_is_not_the_runs_own(
    pipeline: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue(pipeline, 2)
    executor = pipeline.executor()
    asked: list[Any] = []

    def refuse(source: Any) -> Any:
        asked.append(source.run_id)
        raise OSError("a file that is locked for a moment")

    monkeypatch.setattr(executor, "_see", refuse)
    executor.execute(claim(pipeline))
    second = claim(pipeline)

    assert len(executor.execute(second).observation_ids) == 1
    assert asked == [second.job.processing_run_id]


def test_an_image_that_became_unusable_still_fails_at_its_turn(pipeline: Pipeline) -> None:
    sources = queue(pipeline, 2)
    executor = pipeline.executor()
    executor.execute(claim(pipeline))
    finish(executor)
    with Session(pipeline.lib.engine) as session:
        source = session.get(Source, sources[1])
        assert source is not None
        source.state = "RECYCLED"
        session.commit()

    with pytest.raises(ProcessingExecutionError):
        executor.execute(claim(pipeline))


def test_what_was_found_for_a_run_that_never_comes_is_forgotten(pipeline: Pipeline) -> None:
    queue(pipeline, 2)
    executor = pipeline.executor()
    executor.execute(claim(pipeline))
    assert len(executor._ahead) == 1

    executor.rest()

    assert executor._ahead == {}
    executor.close()


def test_an_image_that_ended_the_worker_is_not_tried_again(
    pipeline: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue(pipeline, 2)
    executor = pipeline.executor()

    def crash(source: Any) -> Any:
        raise WorkerFailedError("the worker died")

    monkeypatch.setattr(executor, "_see", crash)
    executor.execute(claim(pipeline))
    calls = pipeline.perception.calls

    with pytest.raises(WorkerFailedError):
        executor.execute(claim(pipeline))

    assert pipeline.perception.calls == calls


def test_an_image_cancelled_meanwhile_never_reaches_the_worker(
    pipeline: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue(pipeline, 2)
    executor = pipeline.executor()
    lease, detect, decode = WorkerLease(), pipeline.perception.detect, executor._decode

    def at_its_turn(pixels: Any) -> Any:
        with lease.held():
            return detect(pixels)

    def cancelled_while_it_is_read(source: Any) -> Any:
        if isinstance(source, _Next):
            with Session(pipeline.lib.engine) as session:
                job = session.get(Job, source.job_id)
                assert job is not None
                job.state = "CANCELLED"
                session.commit()
        return decode(source)

    monkeypatch.setattr(pipeline.perception, "detect", at_its_turn)
    monkeypatch.setattr(executor, "_decode", cancelled_while_it_is_read)
    executor.execute(claim(pipeline))

    (ahead,) = executor._ahead.values()
    assert isinstance(ahead.exception(), RequestCancelledError)
    assert pipeline.perception.calls == 2  # (the first image's own two)


def test_closing_keeps_the_run_in_hand_and_looks_no_further(
    pipeline: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue(pipeline, 4)
    executor = pipeline.executor()
    lease, detect, closing = WorkerLease(), pipeline.perception.detect, threading.Event()

    def at_its_turn(pixels: Any) -> Any:
        if threading.current_thread() is not threading.main_thread():
            assert closing.wait(30)
        with lease.held():
            return detect(pixels)

    monkeypatch.setattr(pipeline.perception, "detect", at_its_turn)
    executor.execute(claim(pipeline))
    second = claim(pipeline)
    executor.leave()
    closing.set()

    assert len(executor.execute(second).observation_ids) == 1
    assert pipeline.perception.calls == 2 * 2  # the two runs, each once; the third gave up
    assert executor._ahead == {}
    executor.close()


def test_a_file_that_is_not_the_librarys_own_waits_for_its_turn(pipeline: Pipeline) -> None:
    sources = queue(pipeline, 2)
    with Session(pipeline.lib.engine) as session:
        source = session.get(Source, sources[1])
        assert source is not None
        original = session.get(Artifact, source.original_artifact_id)
        assert original is not None
        original.storage_mode, original.storage_key = "REFERENCED", None
        original.external_path = "C:/elsewhere/picture.png"
        session.commit()
    executor = pipeline.executor()

    executor.execute(claim(pipeline))

    assert executor._ahead == {}


def test_what_another_plan_found_is_not_used(pipeline: Pipeline) -> None:
    queue(pipeline, 2)
    executor = pipeline.executor()
    executor.execute(claim(pipeline))
    ((run_id, ahead),) = executor._ahead.items()
    other: Future[_Seen] = Future()
    other.set_result(replace(ahead.result(), plan=replace(ahead.result().plan, dimension=3)))
    executor._ahead[run_id] = other
    calls = pipeline.perception.calls

    executor.execute(claim(pipeline))

    assert pipeline.perception.calls == calls + 2  # (looked at again)
