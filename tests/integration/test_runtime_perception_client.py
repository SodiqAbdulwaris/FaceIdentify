"""TST-038 and TST-039 (backend side): running a perception plan against the worker.

Some tests use a real worker process with generated ONNX models (never real weights): they show
that a variant whose provider is missing is skipped and the next one runs, with the variant that
ran reported. The rest script the supervisor's answers, to reach what a real worker cannot be made
to say on demand (an initialisation failure, an answer for the wrong variant, a short answer).
"""

import hashlib
import logging
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest

from backend.api.real import ClientPool
from backend.app.runtime import perception_client
from backend.app.runtime.perception_client import (
    PROVIDER_UNAVAILABLE,
    WORKER_FACTORY,
    PerceptionClient,
    PerceptionError,
    ProviderFallback,
    ProviderUnavailable,
    shared_image,
    supervisor_for,
)
from backend.app.runtime.worker_config import (
    PerceptionPlan,
    PlannedVariant,
    RuntimeUnavailableError,
)
from backend.infrastructure.resources.shared_memory import AttachedSegment, SegmentLedger
from backend.ml.contracts.messages import (
    DetectFacesOutput,
    Detection,
    ExecutionContext,
    ExecutionProvenance,
    GenerateRepresentationsOutput,
    MLError,
    MLRequest,
    MLResponse,
    RepresentationResult,
)
from backend.ml.contracts.protocol import ContractError, MLErrorCode, MLOperation, MLStatus
from backend.ml.perception import alignment, detection
from backend.ml.supervisor.process import ProcessWorker
from backend.ml.supervisor.supervisor import MLSupervisor, SupervisorPolicy, WorkerFailedError
from backend.ml.worker.perception_handlers import DETECTOR, EMBEDDER
from tests.fixtures.deterministic import SeededUUIDs
from tests.fixtures.onnx_models import (
    EMBEDDING_DIMENSION,
    PlantedFace,
    detector_model,
    embedder_model,
)

CPU = "CPUExecutionProvider"
MISSING = "NoSuchExecutionProvider"
DIRECTML = "DmlExecutionProvider"
NO_DIRECTML = "tests.fixtures.directml_cannot_start:build_handlers"
FACE = PlantedFace(level=0, column=40, row=30)
POLICY = SupervisorPolicy(
    handshake_timeout=120,
    request_timeout=120,
    ping_timeout=10,
    shutdown_timeout=10,
    max_restarts=1,
    restart_window=600,
)
LANDMARKS = ((0.3, 0.3), (0.7, 0.3), (0.5, 0.5), (0.3, 0.7), (0.7, 0.7))


def planned(
    path: Path,
    data: bytes,
    kind: str,
    provider: str,
    *,
    component: uuid.UUID,
    runtime_variant: uuid.UUID | None = None,
) -> PlannedVariant:
    return PlannedVariant(
        component_version_id=component,
        runtime_variant_id=runtime_variant or uuid.uuid4(),
        kind=kind,
        contract=detection.VERSION if kind == DETECTOR else alignment.VERSION,
        provider=provider,
        device="cpu",
        package_key="pkg-test",
        model_path=path,
        sha256=hashlib.sha256(data).digest(),
    )


def plan_of(
    detectors: tuple[PlannedVariant, ...], embedders: tuple[PlannedVariant, ...]
) -> PerceptionPlan:
    return PerceptionPlan(uuid.uuid4(), EMBEDDING_DIMENSION, detectors, embedders)


def picture(width: int = 640, height: int = 480) -> np.ndarray[Any, Any]:
    return np.random.default_rng(3).integers(30, 220, (height, width, 3), dtype=np.uint8)


@pytest.fixture(scope="module")
def models(tmp_path_factory: pytest.TempPathFactory) -> dict[str, tuple[Path, bytes]]:
    root = tmp_path_factory.mktemp("models")
    made = {"detector": detector_model((FACE,)), "embedder": embedder_model()}
    paths = {}
    for name, data in made.items():
        paths[name] = root / f"{name}.onnx"
        paths[name].write_bytes(data)
    return {name: (paths[name], made[name]) for name in made}


@pytest.fixture(scope="module")
def two_providers(models: dict[str, tuple[Path, bytes]]) -> PerceptionPlan:
    """Per stage, a variant whose provider does not exist here, then one on the CPU."""
    (dpath, ddata), (epath, edata) = models["detector"], models["embedder"]
    dcomp, ecomp = uuid.uuid4(), uuid.uuid4()
    return plan_of(
        (
            planned(dpath, ddata, DETECTOR, MISSING, component=dcomp),
            planned(dpath, ddata, DETECTOR, CPU, component=dcomp),
        ),
        (
            planned(epath, edata, EMBEDDER, MISSING, component=ecomp),
            planned(epath, edata, EMBEDDER, CPU, component=ecomp),
        ),
    )


@pytest.fixture(scope="module")
def supervisor(two_providers: PerceptionPlan) -> Iterator[MLSupervisor]:
    running = supervisor_for(two_providers, POLICY)
    try:
        yield running
    finally:
        running.stop()


# --- a real worker -------------------------------------------------------------------------------


def test_detect_then_represent_runs_the_variant_whose_provider_exists(
    two_providers: PerceptionPlan, supervisor: MLSupervisor, new_id: SeededUUIDs
) -> None:
    client = PerceptionClient(supervisor, two_providers, new_id=new_id)
    found = client.detect(picture(), context=ExecutionContext(job_id="job-1"))
    (face,) = found.detections
    assert found.ran is two_providers.detector[1]  # (the missing provider was skipped)
    assert found.ran.provider == CPU
    result = client.represent(picture(), found.detections)
    assert result.ran is two_providers.embedder[1]
    (vector,) = result.vectors
    assert vector.detection_index == face.detection_index
    assert vector.vector.shape == (EMBEDDING_DIMENSION,)
    assert vector.vector.dtype == np.dtype("<f4")
    assert float(np.linalg.norm(vector.vector)) == pytest.approx(1.0, abs=1e-6)
    assert vector.normalization == alignment.NORMALIZATION
    again = client.represent(
        picture(), found.detections
    )  # (deterministic, and the worker is reused)
    assert np.array_equal(again.vectors[0].vector, vector.vector)


def test_an_image_is_sent_once_for_the_requests_that_share_it(
    two_providers: PerceptionPlan, supervisor: MLSupervisor, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = PerceptionClient(supervisor, two_providers, new_id=uuid.uuid4)
    pixels = picture()
    alone = client.represent(pixels, client.detect(pixels).detections)
    sent: list[int] = []
    put = perception_client._put

    def counted(ledger: SegmentLedger, image: np.ndarray[Any, Any]) -> Any:
        sent.append(1)
        return put(ledger, image)

    monkeypatch.setattr(perception_client, "_put", counted)

    with shared_image(client, pixels):
        found = client.detect(pixels)
        shared = client.represent(pixels, found.detections)
        again = client.represent(pixels, found.detections)  # (the worker no longer keeps it)
        assert sent == [1]
        client.detect(picture(320, 240))  # another image is sent for itself
    client.detect(pixels)  # and so is this one, afterwards

    assert sent == [1, 1, 1]
    for result in (shared, again):
        assert np.array_equal(result.vectors[0].vector, alone.vectors[0].vector)


def test_directml_that_cannot_start_falls_back_to_the_cpu_visibly(
    models: dict[str, tuple[Path, bytes]], caplog: pytest.LogCaptureFixture
) -> None:
    """The Windows default plan (DirectML, then the CPU) on a machine where DirectML is listed
    but its session cannot start: a real worker, the real session loader. The job runs on the CPU,
    the fallback is recorded with DirectML's own error, logged once per stage and shown by
    readiness."""
    (dpath, ddata), (epath, edata) = models["detector"], models["embedder"]
    dcomp, ecomp = uuid.uuid4(), uuid.uuid4()
    plan = plan_of(
        (
            planned(dpath, ddata, DETECTOR, DIRECTML, component=dcomp),
            planned(dpath, ddata, DETECTOR, CPU, component=dcomp),
        ),
        (
            planned(epath, edata, EMBEDDER, DIRECTML, component=ecomp),
            planned(epath, edata, EMBEDDER, CPU, component=ecomp),
        ),
    )

    def supervise(plan: PerceptionPlan, policy: SupervisorPolicy) -> MLSupervisor:
        return MLSupervisor(lambda: ProcessWorker(NO_DIRECTML, plan.worker_config()), policy)

    pool = ClientPool(uuid.uuid4, policy=POLICY, supervise=supervise)
    try:
        with caplog.at_level(logging.WARNING, logger="faceidentify.runtime"):
            client = pool.client_for(plan)
            found = client.detect(picture())
            result = client.represent(picture(), found.detections)
    finally:
        pool.close()
    assert found.ran is plan.detector[1]
    assert result.ran is plan.embedder[1]
    assert len(result.vectors) == 1
    (fallback,) = found.fallbacks
    (failed,) = fallback.failed
    assert failed.variant is plan.detector[0]
    assert failed.code is MLErrorCode.RUNTIME_INITIALIZATION_FAILED
    assert "887A0002" in failed.message
    assert pool.provider_state() == {
        "execution_provider": CPU,
        "provider_fallback": "ACTIVE",
        "execution_device": "CPU",  # what the real worker says it ran on
    }
    assert len(caplog.records) == 2  # one warning per stage
    assert f"preferred {DIRECTML} is not available" in caplog.records[0].getMessage()


def test_pool_shutdown_waits_for_a_representation_output_to_be_released(
    two_providers: PerceptionPlan, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A shutdown after EXECUTE cannot free the worker's output before the client attaches it."""
    supervisors: list[MLSupervisor] = []

    def supervise(plan: PerceptionPlan, policy: SupervisorPolicy) -> MLSupervisor:
        supervisor = supervisor_for(plan, policy)
        supervisors.append(supervisor)
        return supervisor

    pool = ClientPool(uuid.uuid4, policy=POLICY, supervise=supervise)
    client = pool.client_for(two_providers)
    supervisor = supervisors[0]
    reading, release_read, shutdown_started, output_released = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
        threading.Event(),
    )
    errors: list[BaseException] = []
    read = client._read  # noqa: SLF001 - hold the precise output-attachment boundary
    release_output = supervisor.release_output
    stop = supervisor.stop
    close_lease = pool.lease.close

    def paused_read(response: MLResponse, asked: tuple[Any, ...]) -> tuple[Any, ...]:
        reading.set()
        assert release_read.wait(10), "the test never released the output reader"
        return read(response, asked)

    def observed_release(request_id: str) -> None:
        release_output(request_id)
        output_released.set()

    def checked_stop() -> None:
        assert output_released.is_set(), "the worker stopped before its output was released"
        stop()

    def observed_close() -> None:
        close_lease()
        shutdown_started.set()

    monkeypatch.setattr(client, "_read", paused_read)
    monkeypatch.setattr(supervisor, "release_output", observed_release)
    monkeypatch.setattr(supervisor, "stop", checked_stop)
    monkeypatch.setattr(pool.lease, "close", observed_close)

    def run(call: Callable[[], None]) -> None:
        try:
            call()
        except BaseException as error:  # keep thread failures in this test's assertions
            errors.append(error)

    def represent() -> None:
        client.represent(picture(), three_faces())

    representation = threading.Thread(target=lambda: run(represent))
    representation.start()
    assert reading.wait(10), "the representation never reached output attachment"

    shutdown = threading.Thread(target=lambda: run(pool.close))
    shutdown.start()
    assert shutdown_started.wait(10), "the shutdown never closed the worker lease"
    release_read.set()
    representation.join(10)
    shutdown.join(10)

    assert not representation.is_alive(), "the representation did not finish"
    assert not shutdown.is_alive(), "the shutdown did not finish"
    assert not errors
    assert output_released.is_set()


def test_the_pool_never_has_more_than_one_live_worker_process_across_plans(
    models: dict[str, tuple[Path, bytes]],
) -> None:
    """#221 with real worker processes: two plans (each worker is started with its own plan's
    configuration) share one process at a time, through plan changes, a crash and its restart,
    concurrent jobs on both plans, and shutdown. Every start checks that no other worker is
    alive."""
    (dpath, ddata), (epath, edata) = models["detector"], models["embedder"]

    def cpu_plan() -> PerceptionPlan:
        return plan_of(
            (planned(dpath, ddata, DETECTOR, CPU, component=uuid.uuid4()),),
            (planned(epath, edata, EMBEDDER, CPU, component=uuid.uuid4()),),
        )

    first, second = cpu_plan(), cpu_plan()
    spawned: list[ProcessWorker] = []

    def live() -> int:
        return sum(worker.is_alive() for worker in spawned)

    def supervise(plan: PerceptionPlan, policy: SupervisorPolicy) -> MLSupervisor:
        def spawn() -> ProcessWorker:
            assert live() == 0, "a worker was started while another was alive"
            spawned.append(ProcessWorker(WORKER_FACTORY, plan.worker_config()))
            return spawned[-1]

        return MLSupervisor(spawn, policy)

    pool = ClientPool(uuid.uuid4, policy=POLICY, supervise=supervise)
    errors: list[BaseException] = []
    try:
        on_first, on_second = pool.client_for(first), pool.client_for(second)
        assert on_first.detect(picture()).ran is first.detector[0]
        assert (len(spawned), live()) == (1, 1)
        assert on_second.detect(picture()).ran is second.detector[0]  # the plan changed
        assert (len(spawned), live()) == (2, 1)
        on_second.detect(picture())  # the same plan again reuses its worker
        assert (len(spawned), live()) == (2, 1)

        spawned[-1].kill()  # the worker crashes between requests
        assert live() == 0
        assert on_second.detect(picture()).ran is second.detector[0]  # restarted, alone
        assert (len(spawned), live()) == (3, 1)

        def job(plan: PerceptionPlan) -> None:
            try:
                client = pool.client_for(plan)  # (a client belongs to one thread, one job)
                for _ in range(2):
                    found = client.detect(picture())
                    client.represent(picture(), found.detections)
            except BaseException as error:  # keep thread failures in this test's assertions
                errors.append(error)

        threads = [threading.Thread(target=job, args=(p,)) for p in (first, second, first)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(120)
            assert not thread.is_alive(), "a job never finished"
        assert not errors
        assert live() == 1
        assert pool.worker_state() == "READY"
    finally:
        pool.close()
    assert live() == 0  # shutdown leaves no worker behind


def test_a_picture_with_no_face_is_a_result_and_nothing_is_embedded(
    two_providers: PerceptionPlan, supervisor: MLSupervisor, new_id: SeededUUIDs
) -> None:
    client = PerceptionClient(supervisor, two_providers, new_id=new_id)
    empty = client.detect(np.zeros((480, 640, 3), np.uint8))
    assert empty.detections == ()
    assert empty.ran is two_providers.detector[1]
    nothing = client.represent(np.zeros((480, 640, 3), np.uint8), empty.detections)
    assert nothing.vectors == ()
    assert nothing.ran is None  # (no worker call was made)


def test_every_provider_missing_is_reported_with_a_reason_each_and_nothing_is_substituted(
    models: dict[str, tuple[Path, bytes]], new_id: SeededUUIDs
) -> None:
    (dpath, ddata), (epath, edata) = models["detector"], models["embedder"]
    component = uuid.uuid4()
    plan = plan_of(
        (
            planned(dpath, ddata, DETECTOR, MISSING, component=component),
            planned(dpath, ddata, DETECTOR, "AnotherMissingProvider", component=component),
        ),
        (planned(epath, edata, EMBEDDER, CPU, component=uuid.uuid4()),),
    )
    running = supervisor_for(plan, POLICY)
    try:
        with pytest.raises(RuntimeUnavailableError) as raised:
            PerceptionClient(running, plan, new_id=new_id).detect(picture())
        assert raised.value.what == "the face detector"
        assert len(raised.value.reasons) == 2
        assert MISSING in raised.value.reasons[0]
        assert "pkg-test" in raised.value.reasons[0]
        assert "AnotherMissingProvider" in raised.value.reasons[1]
    finally:
        running.stop()


def test_a_model_that_does_not_match_its_digest_is_an_error_not_a_reason_to_try_another(
    models: dict[str, tuple[Path, bytes]], new_id: SeededUUIDs
) -> None:
    (dpath, ddata), (epath, edata) = models["detector"], models["embedder"]
    component = uuid.uuid4()
    damaged = planned(dpath, b"not the model", DETECTOR, CPU, component=component)
    good = planned(dpath, ddata, DETECTOR, CPU, component=component)
    plan = plan_of((damaged, good), (planned(epath, edata, EMBEDDER, CPU, component=uuid.uuid4()),))
    running = supervisor_for(plan, POLICY)
    try:
        with pytest.raises(PerceptionError) as raised:
            PerceptionClient(running, plan, new_id=new_id).detect(picture())
        assert raised.value.code is MLErrorCode.COMPONENT_LOAD_FAILED
    finally:
        running.stop()


# --- scripted answers -------------------------------------------------------------------------


class Scripted:
    """A supervisor that answers from a script and remembers what it was asked and told."""

    def __init__(self, answer: Callable[[MLRequest], MLResponse]) -> None:
        self.answer = answer
        self.requests: list[MLRequest] = []
        self.released: list[str] = []

    def execute(self, request: MLRequest) -> MLResponse:
        self.requests.append(request)
        return self.answer(request)

    def release_output(self, request_id: str) -> None:
        self.released.append(request_id)


def variant(provider: str, kind: str = DETECTOR) -> PlannedVariant:
    return planned(Path("model.onnx"), b"x", kind, provider, component=uuid.uuid4())


def error_response(request: MLRequest, code: MLErrorCode, message: str = "no") -> MLResponse:
    return MLResponse(
        request.request_id, MLStatus.ERROR, request.operation, error=MLError(code, message)
    )


def ran(request: MLRequest, **override: str) -> ExecutionProvenance:
    fields = {
        "component_version_id": request.component,
        "runtime_variant_id": request.options["runtime_variant_id"],
        "provider": CPU,
        "device": "cpu",
    } | override
    return ExecutionProvenance(**fields)


def detected(request: MLRequest, count: int = 1) -> MLResponse:
    faces = tuple(Detection(0, n, (0.1, 0.1, 0.5, 0.5), 0.9, LANDMARKS) for n in range(count))
    return MLResponse(
        request.request_id,
        MLStatus.SUCCESS,
        request.operation,
        execution=ran(request),
        output=DetectFacesOutput(faces),
    )


def client_of(script: Scripted, plan: PerceptionPlan, new_id: SeededUUIDs) -> PerceptionClient:
    return PerceptionClient(cast(MLSupervisor, script), plan, new_id=new_id)


@pytest.mark.parametrize("code", sorted(PROVIDER_UNAVAILABLE))
def test_only_a_provider_that_cannot_run_moves_on_to_the_next_variant(
    code: MLErrorCode, new_id: SeededUUIDs
) -> None:
    first, second = variant(MISSING), variant(CPU)
    plan = plan_of((first, second), ())
    script = Scripted(
        lambda r: error_response(r, code, "cannot") if len(script.requests) == 1 else detected(r)
    )
    found = client_of(script, plan, new_id).detect(picture(64, 64))
    assert found.ran is second
    assert found.fallbacks == (
        ProviderFallback((ProviderUnavailable(first, code, "cannot"),), second),
    )
    assert [r.options["runtime_variant_id"] for r in script.requests] == [
        str(first.runtime_variant_id),
        str(second.runtime_variant_id),
    ]


def test_a_fallback_records_every_unavailable_provider_before_the_selected_variant(
    new_id: SeededUUIDs,
) -> None:
    first, second, selected = variant(MISSING), variant("Other"), variant(CPU)
    plan = plan_of((first, second, selected), ())
    script = Scripted(
        lambda request: (
            detected(request)
            if request.options["runtime_variant_id"] == str(selected.runtime_variant_id)
            else error_response(
                request, MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE, "cannot execute"
            )
        )
    )

    found = client_of(script, plan, new_id).detect(picture(64, 64))

    assert found.fallbacks == (
        ProviderFallback(
            (
                ProviderUnavailable(
                    first, MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE, "cannot execute"
                ),
                ProviderUnavailable(
                    second, MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE, "cannot execute"
                ),
            ),
            selected,
        ),
    )


def test_a_provider_change_is_still_reported_when_the_request_that_met_it_failed(
    new_id: SeededUUIDs,
) -> None:
    first, second = variant(MISSING), variant(CPU)
    codes = [MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE, MLErrorCode.INVALID_INPUT]
    script = Scripted(
        lambda r: (
            error_response(r, codes[len(script.requests) - 1], "no")
            if len(script.requests) <= len(codes)
            else detected(r)
        )
    )
    client = client_of(script, plan_of((first, second), ()), new_id)
    with pytest.raises(PerceptionError):
        client.detect(picture(64, 64))

    told, after = client.detect(picture(64, 64)), client.detect(picture(64, 64))

    unavailable = ProviderUnavailable(first, MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE, "no")
    assert told.fallbacks == (ProviderFallback((unavailable,), second),)
    assert after.fallbacks == ()  # said once


def test_on_ran_hears_the_variant_that_actually_ran_and_only_on_success(
    new_id: SeededUUIDs,
) -> None:
    first, second = variant(MISSING), variant(CPU)
    plan = plan_of((first, second), ())
    script = Scripted(
        lambda r: (
            error_response(r, MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE)
            if len(script.requests) == 1
            else detected(r)
        )
    )
    heard: list[PlannedVariant] = []
    client = PerceptionClient(
        cast(MLSupervisor, script), plan, new_id=new_id, on_ran=lambda ran, _: heard.append(ran)
    )

    client.detect(picture(64, 64))
    assert heard == [second]  # not the provider that was refused

    script.answer = lambda r: error_response(r, MLErrorCode.INFERENCE_FAILED)
    with pytest.raises(PerceptionError):
        client.detect(picture(64, 64))
    assert heard == [second]  # a failure is not a run


def test_on_ran_hears_the_device_the_worker_says_it_ran_on(new_id: SeededUUIDs) -> None:
    plan = plan_of((variant(CPU),), ())
    script = Scripted(
        lambda r: MLResponse(
            r.request_id,
            MLStatus.SUCCESS,
            r.operation,
            execution=ran(r, adapter="NVIDIA GeForce RTX 4070 Laptop GPU"),
            output=DetectFacesOutput(()),
        )
    )
    heard: list[str] = []
    client = PerceptionClient(
        cast(MLSupervisor, script),
        plan,
        new_id=new_id,
        on_ran=lambda _, device: heard.append(device),
    )

    client.detect(picture(64, 64))

    assert heard == ["NVIDIA GeForce RTX 4070 Laptop GPU"]


def test_the_two_provider_codes_are_exactly_these() -> None:
    assert PROVIDER_UNAVAILABLE == {
        MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE,
        MLErrorCode.RUNTIME_INITIALIZATION_FAILED,
    }


@pytest.mark.parametrize(
    "code", [c for c in MLErrorCode if c not in PROVIDER_UNAVAILABLE], ids=lambda c: c.value
)
def test_every_other_error_is_raised_and_no_other_variant_is_tried(
    code: MLErrorCode, new_id: SeededUUIDs
) -> None:
    plan = plan_of((variant(CPU), variant(CPU)), ())
    script = Scripted(lambda r: error_response(r, code, "it failed"))
    with pytest.raises(PerceptionError) as raised:
        client_of(script, plan, new_id).detect(picture(64, 64))
    assert raised.value.code is code
    assert raised.value.message == "it failed"
    assert len(script.requests) == 1


def test_a_variant_ruled_out_stays_out_for_later_calls_and_the_reasons_are_kept(
    new_id: SeededUUIDs,
) -> None:
    first, second = variant(MISSING), variant(CPU)
    plan = plan_of((first, second), ())
    script = Scripted(
        lambda r: (
            error_response(r, MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE, "no such provider")
            if r.options["runtime_variant_id"] == str(first.runtime_variant_id)
            else detected(r)
        )
    )
    client = client_of(script, plan, new_id)
    client.detect(picture(64, 64))
    client.detect(picture(64, 64))
    asked = [r.options["runtime_variant_id"] for r in script.requests]
    assert asked == [str(first.runtime_variant_id), str(second.runtime_variant_id)] + [
        str(second.runtime_variant_id)
    ]


def test_when_everything_is_ruled_out_the_reasons_name_each_variant(new_id: SeededUUIDs) -> None:
    plan = plan_of((variant(MISSING), variant("Other")), ())
    script = Scripted(
        lambda r: error_response(r, MLErrorCode.RUNTIME_INITIALIZATION_FAILED, "ran on the CPU")
    )
    client = client_of(script, plan, new_id)
    with pytest.raises(RuntimeUnavailableError) as raised:
        client.detect(picture(64, 64))
    assert [reason.split(" ")[0] for reason in raised.value.reasons] == [MISSING, "Other"]
    assert all("ran on the CPU" in reason for reason in raised.value.reasons)
    with pytest.raises(RuntimeUnavailableError):  # (and a second call asks nobody)
        client.detect(picture(64, 64))
    assert len(script.requests) == 2


def test_a_worker_failure_is_the_supervisors_to_report_and_nothing_is_retried(
    new_id: SeededUUIDs,
) -> None:
    plan = plan_of((variant(CPU), variant(CPU)), ())

    def die(request: MLRequest) -> MLResponse:
        raise WorkerFailedError("the worker died")

    script = Scripted(die)
    with pytest.raises(WorkerFailedError):
        client_of(script, plan, new_id).detect(picture(64, 64))
    assert len(script.requests) == 1


def test_an_answer_from_another_variant_is_refused_and_not_recorded_as_this_one(
    new_id: SeededUUIDs,
) -> None:
    plan = plan_of((variant(CPU),), ())
    other = str(uuid.uuid4())
    script = Scripted(
        lambda r: MLResponse(
            r.request_id,
            MLStatus.SUCCESS,
            r.operation,
            execution=ran(r, runtime_variant_id=other),
            output=DetectFacesOutput(()),
        )
    )
    with pytest.raises(PerceptionError) as raised:
        client_of(script, plan, new_id).detect(picture(64, 64))
    assert raised.value.code is MLErrorCode.INTERNAL_WORKER_ERROR
    assert other in raised.value.message
    assert script.released == [script.requests[0].request_id]


def test_an_answer_for_another_component_is_refused_too(new_id: SeededUUIDs) -> None:
    plan = plan_of((variant(CPU),), ())
    script = Scripted(
        lambda r: MLResponse(
            r.request_id,
            MLStatus.SUCCESS,
            r.operation,
            execution=ran(r, component_version_id=str(uuid.uuid4())),
            output=DetectFacesOutput(()),
        )
    )
    with pytest.raises(PerceptionError):
        client_of(script, plan, new_id).detect(picture(64, 64))


def test_the_pixels_segment_is_released_when_the_call_ends_either_way(new_id: SeededUUIDs) -> None:
    plan = plan_of((variant(CPU),), ())
    script = Scripted(lambda r: detected(r))
    client_of(script, plan, new_id).detect(picture(64, 64))
    failing = Scripted(lambda r: error_response(r, MLErrorCode.INFERENCE_FAILED))
    with pytest.raises(PerceptionError):
        client_of(failing, plan, new_id).detect(picture(64, 64))
    for asked in (script, failing):
        (request,) = asked.requests
        (image,) = request.input.images
        with pytest.raises(ContractError) as raised:
            AttachedSegment(image)
        assert raised.value.code is MLErrorCode.SHARED_MEMORY_UNAVAILABLE


def test_pixels_must_be_uint8(new_id: SeededUUIDs) -> None:
    plan = plan_of((variant(CPU),), ())
    script = Scripted(lambda r: detected(r))
    with pytest.raises(ValueError, match="uint8"):
        client_of(script, plan, new_id).detect(picture(8, 8).astype(np.float32))
    assert script.requests == []


class Embedder:
    """A stand-in for the worker's side of GENERATE_REPRESENTATIONS: its own segments."""

    def __init__(self, new_id: SeededUUIDs, *, dimension: int = EMBEDDING_DIMENSION) -> None:
        self.ledger = SegmentLedger(new_id=SeededUUIDs(99))
        self.dimension = dimension

    def answer(
        self,
        request: MLRequest,
        *,
        skip: tuple[int, ...] = (),
        repeat: bool = False,
        dtype: str = "float32",
    ) -> MLResponse:
        faces = [f for f in request.input.faces if f.face_index not in skip]  # type: ignore[union-attr]
        results = []
        for face in faces * (2 if repeat else 1):
            segment = self.ledger.create(dtype, (self.dimension,))
            segment.write(np.full(self.dimension, face.face_index + 1, dtype))
            results.append(
                RepresentationResult(
                    0, face.face_index, self.dimension, dtype, "L2_NORMALIZED", segment.descriptor
                )
            )
        return MLResponse(
            request.request_id,
            MLStatus.SUCCESS,
            request.operation,
            execution=ran(request),
            output=GenerateRepresentationsOutput(tuple(reversed(results))),  # (not our order)
        )


def three_faces() -> tuple[Detection, ...]:
    return tuple(Detection(0, n, (0.1, 0.1, 0.5, 0.5), 0.9, LANDMARKS) for n in (4, 7, 9))


def test_vectors_come_back_per_face_in_the_order_asked_and_outputs_are_released(
    new_id: SeededUUIDs,
) -> None:
    plan = plan_of((), (variant(CPU, EMBEDDER),))
    side = Embedder(new_id)
    script = Scripted(side.answer)
    with side.ledger:
        out = client_of(script, plan, new_id).represent(picture(64, 64), three_faces())
    assert [v.detection_index for v in out.vectors] == [4, 7, 9]
    assert [float(v.vector[0]) for v in out.vectors] == [5.0, 8.0, 10.0]
    assert script.released == [script.requests[0].request_id]
    (request,) = script.requests
    assert [f.face_index for f in request.input.faces] == [4, 7, 9]  # type: ignore[union-attr]
    assert all(f.input_index == 0 for f in request.input.faces)  # type: ignore[union-attr]


def test_an_observer_that_fails_cannot_keep_the_output_from_being_released(
    new_id: SeededUUIDs,
) -> None:
    plan = plan_of((), (variant(CPU, EMBEDDER),))
    side = Embedder(new_id)
    script = Scripted(side.answer)

    def broken(_ran: PlannedVariant, _device: str) -> None:
        raise RuntimeError("the observer failed")

    client = PerceptionClient(cast(MLSupervisor, script), plan, new_id=new_id, on_ran=broken)
    with side.ledger, pytest.raises(RuntimeError, match="observer failed"):
        client.represent(picture(64, 64), three_faces())
    assert script.released == [script.requests[0].request_id]


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(lambda side, r: side.answer(r, skip=(7,)), id="a face is missing"),
        pytest.param(lambda side, r: side.answer(r, repeat=True), id="a face is answered twice"),
    ],
)
def test_an_answer_that_is_not_exactly_for_the_faces_asked_is_refused_and_still_released(
    answer: Callable[[Embedder, MLRequest], MLResponse], new_id: SeededUUIDs
) -> None:
    plan = plan_of((), (variant(CPU, EMBEDDER),))
    side = Embedder(new_id)
    script = Scripted(lambda r: answer(side, r))
    with side.ledger, pytest.raises(PerceptionError) as raised:
        client_of(script, plan, new_id).represent(picture(64, 64), three_faces())
    assert raised.value.code is MLErrorCode.INTERNAL_WORKER_ERROR
    assert script.released == [script.requests[0].request_id]


def test_a_vector_of_the_wrong_length_is_refused_and_still_released(new_id: SeededUUIDs) -> None:
    plan = plan_of((), (variant(CPU, EMBEDDER),))
    side = Embedder(new_id, dimension=EMBEDDING_DIMENSION + 1)
    script = Scripted(side.answer)
    with side.ledger, pytest.raises(PerceptionError) as raised:
        client_of(script, plan, new_id).represent(picture(64, 64), three_faces())
    assert str(EMBEDDING_DIMENSION) in raised.value.message
    assert script.released == [script.requests[0].request_id]


def test_a_vector_that_is_not_float32_is_refused(new_id: SeededUUIDs) -> None:
    plan = plan_of((), (variant(CPU, EMBEDDER),))
    side = Embedder(new_id)
    script = Scripted(lambda r: side.answer(r, dtype="float64"))
    with side.ledger, pytest.raises(PerceptionError) as raised:
        client_of(script, plan, new_id).represent(picture(64, 64), three_faces())
    assert "float64" in raised.value.message
    assert script.released == [script.requests[0].request_id]


def test_a_detection_without_landmarks_is_the_workers_to_refuse(new_id: SeededUUIDs) -> None:
    plan = plan_of((), (variant(CPU, EMBEDDER),))
    script = Scripted(
        lambda r: error_response(r, MLErrorCode.INVALID_INPUT, "a representation needs landmarks")
    )
    bare = (Detection(0, 0, (0.1, 0.1, 0.5, 0.5), 0.9),)
    with pytest.raises(PerceptionError) as raised:
        client_of(script, plan, new_id).represent(picture(64, 64), bare)
    assert raised.value.code is MLErrorCode.INVALID_INPUT
    assert script.released == []  # (an error has no output to release)


def test_the_execution_context_travels_with_the_request_for_diagnostics(
    new_id: SeededUUIDs,
) -> None:
    plan = plan_of((variant(CPU),), (variant(CPU, EMBEDDER),))
    side = Embedder(new_id)
    script = Scripted(
        lambda r: (
            detected(r)
            if r.component == str(plan.detector[0].component_version_id)
            else side.answer(r)
        )
    )
    context = ExecutionContext(job_id="job-1", processing_run_id="run-1")
    client = client_of(script, plan, new_id)
    with side.ledger:
        client.detect(picture(64, 64), context=context)
        client.represent(picture(64, 64), three_faces(), context=context)
        client.detect(picture(64, 64))
    assert [r.execution_context for r in script.requests] == [context, context, ExecutionContext()]


def test_a_detection_can_only_be_represented_once(new_id: SeededUUIDs) -> None:
    plan = plan_of((), (variant(CPU, EMBEDDER),))
    script = Scripted(lambda r: error_response(r, MLErrorCode.INFERENCE_FAILED))
    twice = (*three_faces(), three_faces()[0])
    with pytest.raises(ValueError, match="once"):
        client_of(script, plan, new_id).represent(picture(64, 64), twice)
    assert script.requests == []


def test_a_variant_ruled_out_for_one_stage_is_still_asked_in_the_other(
    new_id: SeededUUIDs,
) -> None:
    shared = uuid.uuid4()
    component = uuid.uuid4()
    detector = planned(
        Path("m.onnx"), b"x", DETECTOR, MISSING, component=component, runtime_variant=shared
    )
    embedder = planned(
        Path("m.onnx"), b"x", EMBEDDER, MISSING, component=component, runtime_variant=shared
    )
    plan = plan_of((detector,), (embedder,))
    side = Embedder(new_id)

    def answer(request: MLRequest) -> MLResponse:
        if request.operation is MLOperation.DETECT_FACES:
            return error_response(request, MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE)
        return side.answer(request)

    script = Scripted(answer)
    client = client_of(script, plan, new_id)
    with side.ledger, pytest.raises(RuntimeUnavailableError):
        client.detect(picture(64, 64))
    with side.ledger:
        out = client.represent(picture(64, 64), three_faces())
    assert out.ran is embedder


class CountingTurn:
    def __init__(self) -> None:
        self.turns = 0

    @contextmanager
    def held(self) -> Iterator[None]:
        self.turns += 1
        yield


def test_requests_inside_a_turn_share_it_and_outside_take_their_own(new_id: SeededUUIDs) -> None:
    script = Scripted(detected)
    lease = CountingTurn()
    client = PerceptionClient(
        cast(MLSupervisor, script), plan_of((variant(CPU),), ()), new_id=new_id, lease=lease
    )

    with client.turn():
        client.detect(picture(64, 64))
        with client.turn():  # (a turn inside a turn is the same turn)
            client.detect(picture(64, 64))
    client.detect(picture(64, 64))

    assert lease.turns == 2  # one for the batch of two (#242), one for the request alone
    assert len(script.requests) == 3


def test_a_client_without_a_lease_has_turns_that_hold_nothing(new_id: SeededUUIDs) -> None:
    client = PerceptionClient(
        cast(MLSupervisor, Scripted(detected)), plan_of((variant(CPU),), ()), new_id=new_id
    )

    with client.turn():
        client.detect(picture(64, 64))
