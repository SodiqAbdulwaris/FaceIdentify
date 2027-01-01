"""The faces of the next queued images are found before their turn; everything else waits for it."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from backend.app.processing.execute_job import (
    AHEAD,
    ExecuteProcessingJob,
    ProcessingExecutionError,
)
from backend.app.processing.scheduler import StartedProcessingJob
from backend.app.sources.models import Source
from tests.fixtures.pipeline import Pipeline

LATER = timedelta(seconds=1)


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
