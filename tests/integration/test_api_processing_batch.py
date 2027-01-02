"""The library batch: counts over every picture, Stop, and Process all (daily-use plan A3 to A6).

As in the job tests, the scheduler is not woken, so a requested run stays queued for as long as a
test needs; the restart test runs the real scheduler.
"""

import asyncio
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import anyio
import pytest
from sqlalchemy import select, update

from backend.api.routes import processing as processing_routes
from backend.app.processing.cancel import CancelProcessingUseCase
from backend.app.processing.models import ProcessingRun
from backend.app.processing.runner import ProcessingRunner
from backend.app.sources.models import Artifact, Source
from tests.fixtures.api import Api, error, imported, processing_app
from tests.fixtures.deterministic import FrozenClock, SeededUUIDs
from tests.fixtures.media import make_clip
from tests.integration.test_api_jobs import set_states
from tests.integration.test_api_processing_routes import finished, process

BATCH = "/api/v1/processing/batch"
RUNS = "/api/v1/processing-runs"


LIBRARY = ("pictures", "done", "active", "failed", "waiting")


def library(body: dict[str, Any]) -> dict[str, int]:
    """The library-wide counts of an answer (the batch and the time it was read are apart)."""
    return {name: body[name] for name in LIBRARY}


async def read(api: Api, since: str | None = None) -> dict[str, Any]:
    response = await api.client.get(BATCH, params={} if since is None else {"since": since})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def counts(api: Api) -> dict[str, int]:
    return library(await read(api))


def run_states(api: Api) -> dict[str, list[str]]:
    """Every run's state, per source id, oldest first."""
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        rows = session.execute(
            select(ProcessingRun.source_id, ProcessingRun.state).order_by(
                ProcessingRun.created_at, ProcessingRun.id
            )
        )
        found: dict[str, list[str]] = {}
        for source_id, state in rows:
            found.setdefault(str(source_id), []).append(state)
        return found


def go_missing(api: Api, source_id: str) -> None:
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        artifact_id = session.scalars(
            select(Source.original_artifact_id).where(Source.id == uuid.UUID(source_id))
        ).one()
        session.execute(update(Artifact).where(Artifact.id == artifact_id).values(state="MISSING"))
        session.commit()


async def pictures(api: Api, how_many: int) -> list[dict[str, Any]]:
    return [
        await imported(api, path=str(api.image(f"p{number:02d}.png"))) for number in range(how_many)
    ]


def hold_the_queue(api: Api) -> None:
    """Nothing is woken: a requested run stays queued."""
    api.backend.wake_scheduler = lambda: None  # type: ignore[method-assign]


async def test_counts_cover_every_picture_not_one_page_and_leave_out_the_rest(
    processing_api: Api,
) -> None:
    api = processing_api
    hold_the_queue(api)
    shelf = await pictures(api, 55)  # more than one 50-item page
    done = await process(api, shelf[0])
    set_states(api, done["id"], "COMPLETED", "COMPLETED")
    await process(api, shelf[1])  # queued
    running = await process(api, shelf[2])
    set_states(api, running["id"], "RUNNING", "RUNNING")
    failed = await process(api, shelf[3])
    set_states(api, failed["id"], "FAILED", "FAILED")
    stopped = await process(api, shelf[4])
    await api.client.post(f"{RUNS}/{stopped['id']}/cancel")
    await api.client.delete(f"/api/v1/sources/{shelf[5]['id']}")  # in the recycle bin
    go_missing(api, shelf[6]["id"])
    video = await imported(api, path=str(make_clip(api.folder / "clip.mp4", seconds=1)))
    await process(api, video)

    assert await counts(api) == {
        "pictures": 53,  # 55, less one recycled and one missing; a video is not a picture
        "done": 1,
        "active": 2,  # one queued, one running
        "failed": 1,
        "waiting": 49,  # 48 never processed and one stopped
    }
    assert (await read(api))["videos"] == 1
    go_missing(api, video["id"])
    assert (await read(api))["videos"] == 0


async def test_stop_cancels_what_is_queued_and_leaves_the_rest_alone(processing_api: Api) -> None:
    api = processing_api
    hold_the_queue(api)
    shelf = await pictures(api, 4)
    first, second, in_hand, finished_one = [await process(api, source) for source in shelf]
    set_states(api, in_hand["id"], "RUNNING", "RUNNING")
    set_states(api, finished_one["id"], "COMPLETED", "COMPLETED")
    video = await imported(api, path=str(make_clip(api.folder / "clip.mp4", seconds=1)))
    queued_video = await process(api, video)

    response = await api.client.post(f"{BATCH}/stop")
    again = await api.client.post(f"{BATCH}/stop")

    assert response.status_code == again.status_code == 202
    states = {run["id"]: run["state"] for run in (await api.client.get(RUNS)).json()["items"]}
    assert states[first["id"]] == states[second["id"]] == "CANCELLED"
    cancelled_jobs = (await api.client.get("/api/v1/jobs", params={"state": "CANCELLED"})).json()
    assert sorted(job["processing_run_id"] for job in cancelled_jobs["items"]) == sorted(
        [first["id"], second["id"]]
    )  # the jobs went with their runs
    assert states[in_hand["id"]] == "RUNNING"  # the picture in hand is left to end by itself
    assert states[finished_one["id"]] == "COMPLETED"  # finished results stay
    assert states[queued_video["id"]] == "PENDING"  # a video was a deliberate click
    assert library(response.json()) == {
        "pictures": 4, "done": 1, "active": 1, "failed": 0, "waiting": 2
    }  # fmt: skip
    assert library(again.json()) == library(response.json())  # a repeat changes nothing


async def test_stop_never_asks_a_run_that_has_just_started_to_stop(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    hold_the_queue(api)
    first, second = [await process(api, source) for source in await pictures(api, 2)]
    cancel = CancelProcessingUseCase.cancel_queued

    def claimed_first(self: CancelProcessingUseCase, run_ids: list[uuid.UUID]) -> Any:
        # the scheduler claimed the first run after Stop looked at the queue
        set_states(api, first["id"], "RUNNING", "RUNNING")
        return cancel(self, run_ids)

    monkeypatch.setattr(CancelProcessingUseCase, "cancel_queued", claimed_first)

    response = await api.client.post(f"{BATCH}/stop")

    assert response.status_code == 202
    states = {run["id"]: run["state"] for run in (await api.client.get(RUNS)).json()["items"]}
    assert states[first["id"]] == "RUNNING"  # left to end by itself
    assert states[second["id"]] == "CANCELLED"
    assert api.backend.library is not None
    use_case = CancelProcessingUseCase(
        api.backend.library.unit_of_work, clock=api.backend.settings.clock
    )
    assert use_case.cancel_queued([uuid.UUID(first["id"])]) == []  # asked directly: still refused


async def test_process_all_goes_on_past_a_picture_deleted_meanwhile(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    hold_the_queue(api)
    shelf = await pictures(api, 2)
    listed = processing_routes._pictures

    def with_a_ghost(session: Any) -> Any:
        return [(uuid.uuid4(), None, False, None), *listed(session)]  # deleted since it was read

    monkeypatch.setattr(processing_routes, "_pictures", with_a_ghost)

    response = await api.client.post(f"{BATCH}/start")

    assert response.status_code == 202
    assert sorted(run_states(api)) == sorted(source["id"] for source in shelf)


async def test_a_stop_that_comes_while_process_all_is_queueing_ends_it_at_once(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    hold_the_queue(api)
    await pictures(api, 3)
    entered, release = threading.Event(), threading.Event()
    schedule = processing_routes._schedule

    def slowly(*args: Any, **kwargs: Any) -> Any:
        queued = schedule(*args, **kwargs)
        entered.set()
        release.wait(30)  # Process all is part way through when Stop arrives
        return queued

    monkeypatch.setattr(processing_routes, "_schedule", slowly)
    starting = asyncio.create_task(api.client.post(f"{BATCH}/start"))
    await anyio.to_thread.run_sync(entered.wait, 30)

    stopping = asyncio.create_task(api.client.post(f"{BATCH}/stop"))
    await asyncio.sleep(0.3)
    waited = not stopping.done()
    release.set()
    await asyncio.gather(starting, stopping)

    assert waited
    # the picture being queued when Stop came is cancelled; the ones not yet reached never queued
    assert [states for states in run_states(api).values()] == [["CANCELLED"]]
    again = await api.client.post(f"{BATCH}/start")  # a later Process all works as usual
    assert again.status_code == 202
    assert sorted(len(states) for states in run_states(api).values()) == [1, 1, 2]


async def test_after_stop_returns_at_most_the_picture_in_hand_goes_on(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api  # the real scheduler is awake
    claim = ProcessingRunner.run_once

    def slowly(self: ProcessingRunner) -> Any:
        time.sleep(0.3)  # each picture takes a while to be picked up
        return claim(self)

    monkeypatch.setattr(ProcessingRunner, "run_once", slowly)
    await pictures(api, 30)  # Process all takes a good while to queue these

    starting = asyncio.create_task(api.client.post(f"{BATCH}/start"))
    await asyncio.sleep(0.15)  # part way through
    response = await api.client.post(f"{BATCH}/stop")
    await starting

    def going() -> list[str]:
        return [s for states in run_states(api).values() for s in states if s != "CANCELLED"]

    assert response.status_code == 202
    assert len(going()) <= 1
    assert len(run_states(api)) < 30  # the pictures not yet reached were never queued
    await asyncio.sleep(1.5)  # the scheduler keeps looking: nothing more is started
    assert len(going()) <= 1
    assert "PENDING" not in going()


def test_stop_asks_the_database_about_runs_not_about_every_picture() -> None:
    statement = processing_routes._queued_picture_runs()

    sql = str(statement)
    assert " IN " not in sql  # (no list of every picture: SQLite refuses too many values)
    assert "JOIN" in sql


async def test_a_process_all_waiting_its_turn_is_ended_by_a_stop_that_came_after_it(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    hold_the_queue(api)
    await pictures(api, 3)
    entered, release = threading.Event(), threading.Event()
    schedule = processing_routes._schedule

    def slowly(*args: Any, **kwargs: Any) -> Any:
        queued = schedule(*args, **kwargs)
        entered.set()
        release.wait(30)
        return queued

    monkeypatch.setattr(processing_routes, "_schedule", slowly)
    first = asyncio.create_task(api.client.post(f"{BATCH}/start"))
    await anyio.to_thread.run_sync(entered.wait, 30)
    second = asyncio.create_task(api.client.post(f"{BATCH}/start"))  # waits for its turn
    await asyncio.sleep(0.2)
    stopping = asyncio.create_task(api.client.post(f"{BATCH}/stop"))
    await asyncio.sleep(0.2)
    release.set()
    await asyncio.gather(first, second, stopping)

    assert all(states == ["CANCELLED"] for states in run_states(api).values())
    assert len(run_states(api)) == 1  # nothing beyond the picture being queued when Stop came


async def test_a_stopped_re_check_leaves_a_finished_picture_done_and_not_a_leftover(
    processing_api: Api,
) -> None:
    api = processing_api
    hold_the_queue(api)
    finished_one, failed_recheck = await pictures(api, 2)
    for source in (finished_one, failed_recheck):
        run = await process(api, source)
        set_states(api, run["id"], "COMPLETED", "COMPLETED")
        assert api.backend.library is not None
        with api.backend.library.session_factory() as session:  # it has an accepted result
            session.execute(
                update(Source)
                .where(Source.id == uuid.UUID(source["id"]))
                .values(current_processing_run_id=uuid.UUID(run["id"]))
            )
            session.commit()
    stopped = await process(api, finished_one, again=True)  # a re-check, then stopped
    await api.client.post(f"{RUNS}/{stopped['id']}/cancel")
    failed = await process(api, failed_recheck, again=True)
    set_states(api, failed["id"], "FAILED", "FAILED")

    before = await counts(api)
    started = await api.client.post(f"{BATCH}/start")

    assert before == {"pictures": 2, "done": 1, "active": 0, "failed": 1, "waiting": 0}
    assert started.status_code == 202
    states = run_states(api)
    assert states[finished_one["id"]] == ["COMPLETED", "CANCELLED"]  # not run again
    assert states[failed_recheck["id"]] == ["COMPLETED", "FAILED", "PENDING"]  # a failure may be


async def test_two_process_all_requests_at_once_queue_each_picture_once(
    processing_api: Api,
) -> None:
    api = processing_api
    hold_the_queue(api)
    shelf = await pictures(api, 6)

    first, second = await asyncio.gather(
        api.client.post(f"{BATCH}/start"), api.client.post(f"{BATCH}/start")
    )

    assert first.status_code == second.status_code == 202
    assert sorted(run_states(api)) == sorted(source["id"] for source in shelf)
    assert all(states == ["PENDING"] for states in run_states(api).values())


async def test_process_all_queues_the_leftovers_once(processing_api: Api) -> None:
    api = processing_api
    hold_the_queue(api)
    shelf = await pictures(api, 6)
    never, stopped, failed, done, busy = shelf[:5]
    run = await process(api, stopped)
    await api.client.post(f"{RUNS}/{run['id']}/cancel")
    run = await process(api, failed)
    set_states(api, run["id"], "FAILED", "FAILED")
    run = await process(api, done)
    set_states(api, run["id"], "COMPLETED", "COMPLETED")
    await process(api, busy)  # already queued
    video = await imported(api, path=str(make_clip(api.folder / "clip.mp4", seconds=1)))

    first = await api.client.post(f"{BATCH}/start")
    second = await api.client.post(f"{BATCH}/start")  # repeated: nothing more is queued

    assert first.status_code == second.status_code == 202
    states = run_states(api)
    assert states[never["id"]] == ["PENDING"]
    assert states[stopped["id"]] == ["CANCELLED", "PENDING"]
    assert states[failed["id"]] == ["FAILED", "PENDING"]
    assert states[done["id"]] == ["COMPLETED"]
    assert states[busy["id"]] == ["PENDING"]
    assert states[shelf[5]["id"]] == ["PENDING"]  # never processed too
    assert video["id"] not in states  # a video waits for its own click
    assert library(second.json()) == library(first.json()) == {
        "pictures": 6, "done": 1, "active": 5, "failed": 0, "waiting": 0
    }  # fmt: skip


async def test_process_all_says_so_when_processing_is_not_available(api: Api) -> None:
    await imported(api, path=str(api.image()))

    error(await api.client.post(f"{BATCH}/start"), 503, "PROCESSING_UNAVAILABLE")

    assert await counts(api) == {"pictures": 1, "done": 0, "active": 0, "failed": 0, "waiting": 1}


async def test_two_requests_for_one_picture_queue_it_once(processing_api: Api) -> None:
    api = processing_api
    hold_the_queue(api)
    source = (await pictures(api, 1))[0]
    await process(api, source)

    refused = await api.client.post(f"/api/v1/sources/{source['id']}/process")

    error(refused, 409, "SOURCE_BUSY")
    assert run_states(api)[source["id"]] == ["PENDING"]


async def test_after_a_restart_the_queue_goes_on_and_process_all_adds_only_what_is_left(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with processing_app(tmp_path, clock, new_id, monkeypatch) as first:
        hold_the_queue(first)
        queued_one, left_over = await pictures(first, 2)
        await process(first, queued_one)  # asked for, and the application closed before it began
        catalog = first.catalog
    assert catalog is not None

    async with processing_app(
        tmp_path, clock, new_id, monkeypatch, catalog=catalog, folder="after-restart"
    ) as second:
        assert (await counts(second))["pictures"] == 2  # the library is as it was
        started = await second.client.post(f"{BATCH}/start")
        assert started.status_code == 202
        runs = {run["source_id"]: run for run in (await second.client.get(RUNS)).json()["items"]}
        assert set(runs) == {queued_one["id"], left_over["id"]}
        for run in runs.values():
            await finished(second, run["id"])
        again = await second.client.post(f"{BATCH}/start")

        assert library(again.json()) == {
            "pictures": 2,
            "done": 2,
            "active": 0,
            "failed": 0,
            "waiting": 0,
        }
        assert all(len(states) == 1 for states in run_states(second).values())  # none twice


async def test_the_batch_counts_only_what_was_queued_since_the_library_went_busy(
    processing_api: Api,
) -> None:
    api = processing_api
    hold_the_queue(api)
    shelf = await pictures(api, 8)
    for source, state in zip(shelf[:3], ["COMPLETED", "COMPLETED", "FAILED"], strict=True):
        run = await process(api, source)  # finished or failed before the batch
        set_states(api, run["id"], state, state)
    idle = await read(api)
    assert idle["batch"] is None  # nothing was asked about
    since = idle["as_of"]
    assert (await read(api, since))["batch"] == {"total": 0, "done": 0, "failed": 0, "active": 0}
    assert (await read(api, since.removesuffix("Z")))["batch"]["total"] == 0  # (no zone: UTC)

    api.clock.advance(seconds=1)
    batch = [await process(api, source) for source in shelf[3:6]]  # this batch: three pictures
    set_states(api, batch[0]["id"], "COMPLETED", "COMPLETED")
    set_states(api, batch[1]["id"], "FAILED", "FAILED")

    assert (await read(api, since))["batch"] == {"total": 3, "done": 1, "failed": 1, "active": 1}

    # more pictures join it and the total grows; a stopped one and a recycled one leave it
    joined = await process(api, shelf[6])
    await api.client.post(f"{RUNS}/{joined['id']}/cancel")
    await process(api, shelf[7])
    await api.client.delete(f"/api/v1/sources/{shelf[3]['id']}")  # (it had finished)

    assert (await read(api, since))["batch"] == {"total": 3, "done": 0, "failed": 1, "active": 2}
    # the library as a whole still counts the older failure and the finished pictures
    assert library(await read(api, since)) == {
        "pictures": 7, "done": 2, "active": 2, "failed": 2, "waiting": 1,
    }  # fmt: skip
