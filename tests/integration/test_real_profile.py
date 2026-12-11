"""The real profile (M5 R2/R3): installed packages, a measured policy file, pooled workers.

Everything here runs on a fixture package (a manifest and files whose hashes match, no real model)
and a stand-in for the perception client. The real models through this same path are exercised by
the local `-m e2e` test; the abstain-only behavior over HTTP is pinned in
`test_api_development_profile.py`.
"""

import asyncio
import base64
import json
import logging
import os
import secrets
import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import select

from backend.api.real import (
    APPROVED_MATCHING,
    PACKAGE_KEY,
    PROVIDERS,
    PROVIDERS_ENV,
    WINDOWS_PROVIDERS,
    ClientPool,
    load_policy,
    policy_path,
    providers_from,
    real_processing,
)
from backend.api.scheduler import SchedulerService
from backend.api.startup import (
    Backend,
    MediaLimits,
    ProcessingSettings,
    ProcessingUnavailableError,
    create_backend_app,
)
from backend.app.lifecycle import OpenLibrary, open_library
from backend.app.memory.models import RepresentationSpace
from backend.app.processing.configuration import ProcessingRequestV1
from backend.app.runtime.models import RuntimePackageInstallation, RuntimeVariant
from backend.app.runtime.package_store import RuntimePackageStore
from backend.app.runtime.perception_client import Detected, FaceVector, Represented
from backend.app.runtime.worker_config import PerceptionPlan, PlannedVariant
from backend.infrastructure.storage.layout import StorageRoots
from backend.ml.contracts.messages import Detection
from backend.ml.contracts.protocol import MLErrorCode, MLOperation
from backend.ml.supervisor.supervisor import MLSupervisor
from tests.factories.models import ModelFactory
from tests.fixtures.api import Api, error, imported, library_settings, serving
from tests.fixtures.catalog_packages import manifest_dict, package_files
from tests.fixtures.deterministic import FrozenClock, SeededUUIDs
from tests.fixtures.onnx_models import EMBEDDING_DIMENSION
from tests.fixtures.processes import acquire_soon, close_streams, kill_tree, start_until
from tests.integration.test_runtime_perception_client import (
    Embedder,
    Scripted,
    detected,
    error_response,
)
from tests.integration.test_runtime_perception_client import picture as pixels

KEY = "reference-cpu"
ABSTAIN_ONLY = {
    "schema_version": 1,
    "version": "buffalo-l-abstain-only-v1",
    "min_detection_score": 0.5,
    "new_identity_ceiling": -1.0,
    "match_threshold": 2.0,
    "margin": 2.0,
}
APPROVED: dict[str, Any] = {
    "schema_version": 1,
    "version": next(iter(APPROVED_MATCHING)),
    **next(iter(APPROVED_MATCHING.values())),
}


# --- the pieces -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, PROVIDERS),
        ("", PROVIDERS),
        ("   ", PROVIDERS),
        ("CPUExecutionProvider", ("CPUExecutionProvider",)),
        (
            "CUDAExecutionProvider, CPUExecutionProvider",
            ("CUDAExecutionProvider", "CPUExecutionProvider"),
        ),
    ],
)
def test_the_providers_come_from_the_environment_cpu_by_default(
    value: str | None, expected: tuple[str, ...]
) -> None:
    assert providers_from({} if value is None else {PROVIDERS_ENV: value}, "linux") == expected


@pytest.mark.parametrize("value", [None, "", "   "])
def test_windows_defaults_to_directml_then_the_cpu_and_cuda_only_when_named(
    value: str | None,
) -> None:
    unset = {} if value is None else {PROVIDERS_ENV: value}
    assert providers_from(unset, "win32") == ("DmlExecutionProvider", "CPUExecutionProvider")
    assert WINDOWS_PROVIDERS == ("DmlExecutionProvider", "CPUExecutionProvider")
    named = {PROVIDERS_ENV: "CUDAExecutionProvider,CPUExecutionProvider"}
    assert providers_from(named, "win32") == ("CUDAExecutionProvider", "CPUExecutionProvider")


@pytest.mark.parametrize(
    "value", ["CUDAExecutionProviderr", "CPUExecutionProvider,CPUExecutionProvider", "CUDA,"]
)
def test_a_provider_typo_or_repeat_is_an_error_never_a_silent_cpu(value: str) -> None:
    with pytest.raises(ValueError, match=PROVIDERS_ENV):
        providers_from({PROVIDERS_ENV: value})


def test_the_policy_file_is_read_from_the_local_state_and_must_be_usable(tmp_path: Path) -> None:
    with pytest.raises(ProcessingUnavailableError, match="no measured decision policy"):
        load_policy(tmp_path, KEY)

    path = policy_path(tmp_path, KEY)
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ProcessingUnavailableError, match="cannot be read"):
        load_policy(tmp_path, KEY)

    path.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ProcessingUnavailableError, match="not an object"):
        load_policy(tmp_path, KEY)

    path.unlink()
    path.mkdir()  # a folder where the file should be: unreadable, not "missing"
    with pytest.raises(ProcessingUnavailableError, match="cannot be read"):
        load_policy(tmp_path, KEY)

    path.rmdir()
    path.write_text(json.dumps(ABSTAIN_ONLY), encoding="utf-8")
    assert load_policy(tmp_path, KEY) == ABSTAIN_ONLY


def variant(n: int, kind: str) -> PlannedVariant:
    return PlannedVariant(
        component_version_id=uuid.UUID(int=n),
        runtime_variant_id=uuid.UUID(int=100 + n),
        kind=kind,
        contract="c",
        provider="CPUExecutionProvider",
        device="CPU",
        package_key=KEY,
        model_path=Path("m.onnx"),
        sha256=b"x" * 32,
    )


@dataclass
class FakeSupervisor:
    stopped: int = 0
    state: str = "STOPPED"
    refuses: bool = False

    def stop(self) -> None:
        self.stopped += 1
        if self.refuses:
            raise RuntimeError("will not stop")


def plan(space: int, n: int) -> PerceptionPlan:
    return PerceptionPlan(
        uuid.UUID(int=space),
        4,
        (variant(n, "FACE_DETECTOR"),),
        (variant(n + 1, "FACE_REPRESENTATION"),),
    )


def supervised() -> tuple[list[FakeSupervisor], Any]:
    made: list[FakeSupervisor] = []

    def supervise(_plan: PerceptionPlan, _policy: Any) -> Any:
        made.append(FakeSupervisor())
        return made[-1]

    return made, supervise


def test_a_supervisor_per_plan_is_kept_and_all_are_stopped_at_the_end() -> None:
    """A supervisor holds its plan's worker configuration and crash-loop record; that only one of
    them ever has a live worker is shown in test_pool_lease and, with real processes, in
    test_runtime_perception_client (#221)."""
    made, supervise = supervised()
    pool = ClientPool(uuid.uuid4, supervise=supervise)

    first = pool.client_for(plan(1, 1))
    again = pool.client_for(plan(1, 1))
    pool.client_for(plan(1, 5))  # other variants
    pool.client_for(plan(2, 1))  # another space

    assert len(made) == 3  # the same plan reused its supervisor; the others have their own
    assert first is not again  # but a client is never shared between jobs
    assert first._supervisor is again._supervisor

    pool.close()
    assert [s.stopped for s in made] == [1, 1, 1]
    pool.close()  # nothing left to stop
    assert [s.stopped for s in made] == [1, 1, 1]
    pool.client_for(plan(1, 1))  # a pool used again starts afresh
    assert len(made) == 4


def test_a_client_carries_nothing_from_one_job_to_the_next() -> None:
    _, supervise = supervised()
    pool = ClientPool(uuid.uuid4, supervise=supervise)

    first = pool.client_for(plan(1, 1))
    first._ruled_out[("FACE_DETECTOR", uuid.UUID(int=101))] = "CUDA would not start"
    second = pool.client_for(plan(1, 1))

    assert second._ruled_out == {}  # so it tries its preferred provider


def test_a_worker_that_will_not_stop_does_not_keep_the_others_running_and_is_retried() -> None:
    made, supervise = supervised()
    pool = ClientPool(uuid.uuid4, supervise=supervise)
    for space in (1, 2, 3):
        pool.client_for(plan(space, 1))
    made[0].refuses = True

    with pytest.raises(RuntimeError, match="will not stop"):
        pool.close()

    assert [s.stopped for s in made] == [1, 1, 1]  # every worker got its turn
    made[0].refuses = False
    pool.close()  # the one that failed is tried again; the others are not stopped twice
    assert [s.stopped for s in made] == [2, 1, 1]


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        ([], "NOT_STARTED"),
        (["STOPPED"], "NOT_STARTED"),
        (["STOPPING"], "NOT_STARTED"),
        (["READY"], "READY"),
        (["BUSY"], "READY"),
        (["STARTING"], "STARTING"),
        (["FAILED"], "FAILED"),
        (["UNAVAILABLE"], "UNAVAILABLE"),
        (["FAILED", "READY"], "READY"),  # another plan's past failure is not the worker's state
        (["READY", "STOPPED"], "NOT_STARTED"),
    ],
)
def test_the_worker_state_reported_to_readiness_is_the_active_supervisors_own(
    states: list[str], expected: str
) -> None:
    made, supervise = supervised()
    pool = ClientPool(uuid.uuid4, supervise=supervise)
    for space, state in enumerate(states, start=1):
        pool.client_for(plan(space, 1))
        pool.activate(cast(MLSupervisor, made[-1]))  # (what a request's turn does)
        made[-1].state = state

    assert pool.worker_state() == expected


def test_no_worker_is_reported_before_a_request_has_had_a_turn() -> None:
    made, supervise = supervised()
    pool = ClientPool(uuid.uuid4, supervise=supervise)
    pool.client_for(plan(1, 1))
    made[0].state = "READY"  # (a supervisor nobody has used cannot be READY; the pool asks none)

    assert pool.worker_state() == "NOT_STARTED"


class Machine:
    """A worker that answers like the real one: CUDA variants refuse to start until `cuda` is on."""

    def __init__(self, cuda_ids: set[str]) -> None:
        self.cuda = False
        self.cuda_ids = cuda_ids
        self.side = Embedder(SeededUUIDs(7))
        self.script = Scripted(self.answer)

    def answer(self, request: Any) -> Any:
        if not self.cuda and request.options["runtime_variant_id"] in self.cuda_ids:
            return error_response(request, MLErrorCode.RUNTIME_VARIANT_NOT_AVAILABLE)
        if request.operation is MLOperation.DETECT_FACES:
            return detected(request)
        return self.side.answer(request)

    def supervise(self, _plan: PerceptionPlan, _policy: Any) -> MLSupervisor:
        return cast(MLSupervisor, self.script)


def job(pool: ClientPool, accelerated: PerceptionPlan) -> None:
    """What one processing job asks of its client: detect, then represent."""
    client = pool.client_for(accelerated)
    found = client.detect(pixels(64, 64))
    client.represent(pixels(64, 64), found.detections)


def test_readiness_reports_the_provider_that_ran_and_a_fallback_is_logged_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cuda = replace(variant(1, "FACE_DETECTOR"), provider="CUDAExecutionProvider", device="GPU")
    embed_cuda = replace(variant(3, "FACE_REPRESENTATION"), provider="CUDAExecutionProvider")
    accelerated = PerceptionPlan(
        uuid.UUID(int=1),
        EMBEDDING_DIMENSION,
        (cuda, variant(2, "FACE_DETECTOR")),
        (embed_cuda, variant(4, "FACE_REPRESENTATION")),
    )
    machine = Machine({str(cuda.runtime_variant_id), str(embed_cuda.runtime_variant_id)})
    pool = ClientPool(uuid.uuid4, supervise=machine.supervise)
    assert pool.provider_state() == {
        "execution_provider": "NOT_STARTED",
        "provider_fallback": "NONE",
        "execution_device": "NOT_STARTED",
    }

    with machine.side.ledger, caplog.at_level(logging.INFO, logger="faceidentify.runtime"):
        for _ in range(3):  # three jobs on a machine where CUDA cannot start
            job(pool, accelerated)
    assert pool.provider_state() == {
        "execution_provider": "CPUExecutionProvider",
        "provider_fallback": "ACTIVE",
        "execution_device": "CPUExecutionProvider",  # (this fake worker names no device)
    }
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2  # once per stage, not once per job
    assert "preferred CUDAExecutionProvider is not available" in warnings[0].getMessage()
    assert len(machine.script.released) == 3  # every job's embedding output was released

    caplog.clear()
    machine.cuda = True  # the accelerator works again (a later start, a fixed driver)
    with machine.side.ledger, caplog.at_level(logging.INFO, logger="faceidentify.runtime"):
        job(pool, accelerated)
    assert pool.provider_state() == {
        "execution_provider": "CUDAExecutionProvider",
        "provider_fallback": "NONE",
        "execution_device": "CUDAExecutionProvider",
    }
    assert [r.levelno for r in caplog.records] == [logging.INFO, logging.INFO]


def test_a_stage_with_one_variant_is_never_a_fallback() -> None:
    machine = Machine(set())
    pool = ClientPool(uuid.uuid4, supervise=machine.supervise)
    single = PerceptionPlan(
        uuid.UUID(int=2),
        EMBEDDING_DIMENSION,
        (variant(1, "FACE_DETECTOR"),),
        (variant(2, "FACE_REPRESENTATION"),),
    )
    with machine.side.ledger:
        job(pool, single)
    assert pool.provider_state() == {
        "execution_provider": "CPUExecutionProvider",
        "provider_fallback": "NONE",
        "execution_device": "CPUExecutionProvider",
    }


def test_readiness_names_the_device_each_stage_ran_on() -> None:
    """Owner decision 2026-11-12: show which device is in use, beside the provider."""
    pool = ClientPool(uuid.uuid4, supervise=Machine(set()).supervise)
    plan = PerceptionPlan(
        uuid.UUID(int=3),
        EMBEDDING_DIMENSION,
        (variant(1, "FACE_DETECTOR"),),
        (variant(2, "FACE_REPRESENTATION"),),
    )
    gpu = "NVIDIA GeForce RTX 4070 Laptop GPU"

    pool._record(plan, plan.detector[0], gpu)
    pool._record(plan, plan.embedder[0], gpu)

    assert pool.provider_state()["execution_device"] == gpu


@pytest.mark.parametrize("key", ["../x", "a/b", "a\\b", "", ".hidden", "a..b", "x y"])
def test_a_package_key_names_a_file_never_a_path(key: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not a package key"):
        policy_path(tmp_path, key)


# --- the profile against a real library -------------------------------------------------------


@dataclass
class World:
    settings: Any
    folder: Path
    policy_file: Path = field(init=False)

    def __post_init__(self) -> None:
        self.policy_file = policy_path(self.settings.local_state_root, KEY)


@pytest.fixture
def world(tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs) -> World:
    return World(library_settings(tmp_path, clock, new_id), tmp_path / "pictures")


def install_package(world: World, clock: FrozenClock, new_id: SeededUUIDs) -> Path:
    """Put the fixture package into the machine-local store, the way the installer does."""
    source = package_files(world.folder.parent / "source", manifest_dict(KEY))
    settings = world.settings
    with open_library(
        library_root=settings.library_root,
        local_state_root=settings.local_state_root,
        clock=clock,
        new_id=new_id,
        retry=settings.retry,
        transaction_retry=settings.transaction_retry,
        index_batch=50,
        max_index_passes=5,
    ) as library:
        return library.packages.install(source, {}).path


def write_policy(world: World, policy: dict[str, Any] | None = None) -> None:
    world.policy_file.parent.mkdir(parents=True, exist_ok=True)
    world.policy_file.write_text(json.dumps(policy or ABSTAIN_ONLY), encoding="utf-8")


@contextmanager
def opened(world: World, clock: FrozenClock, new_id: SeededUUIDs) -> Iterator[OpenLibrary]:
    settings = world.settings
    with open_library(
        library_root=settings.library_root,
        local_state_root=settings.local_state_root,
        clock=clock,
        new_id=new_id,
        retry=settings.retry,
        transaction_retry=settings.transaction_retry,
        index_batch=50,
        max_index_passes=5,
    ) as library:
        yield library


def test_the_profile_registers_the_package_and_builds_the_request_from_catalog_and_policy(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    install_package(world, clock, new_id)
    write_policy(world)
    processing = real_processing(world.settings, package_key=KEY)
    with opened(world, clock, new_id) as library:
        assert processing.prepare is not None
        assert processing.prepare(library) == {
            "runtime_package": "READY",
            "library_packages": "READY",
        }

        request = library.unit_of_work.read(processing.request_for)

    parsed = ProcessingRequestV1.parse(request)  # the real validator accepts it as built
    assert parsed.decision_policy["match_threshold"] == 2.0  # automatic matching off
    assert parsed.decision_policy["version"] == "buffalo-l-abstain-only-v1"
    assert (
        request["calibration"]["mode"] == "UNCALIBRATED"
    )  # raw cosine scores, never probabilities
    assert request["runtime_policy"] == {
        "schema_version": 1,
        "providers": ["CPUExecutionProvider"],
        "allow_fallback": False,
    }


def test_two_providers_allow_the_planned_fallback_one_does_not(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    install_package(world, clock, new_id)
    write_policy(world)
    both = ("CUDAExecutionProvider", "CPUExecutionProvider")
    processing = real_processing(world.settings, package_key=KEY, providers=both)
    with opened(world, clock, new_id) as library:
        assert processing.prepare is not None
        processing.prepare(library)
        request = library.unit_of_work.read(processing.request_for)

    assert request["runtime_policy"]["providers"] == list(both)
    assert request["runtime_policy"]["allow_fallback"] is True


def test_without_the_package_or_a_valid_policy_nothing_is_decided(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    processing = real_processing(world.settings, package_key=KEY)
    assert processing.prepare is not None
    with opened(world, clock, new_id) as library:
        assert processing.prepare(library) == {
            "runtime_package": "UNAVAILABLE",
            "library_packages": "READY",
        }  # nothing there
        with pytest.raises(ProcessingUnavailableError, match="is not installed"):
            library.unit_of_work.read(processing.request_for)

        source = package_files(world.folder.parent / "again", manifest_dict(KEY))
        library.packages.install(source, {})
        assert processing.prepare(library) == {
            "runtime_package": "READY",
            "library_packages": "READY",
        }  # found, registered
        with pytest.raises(ProcessingUnavailableError, match="no measured decision policy"):
            library.unit_of_work.read(processing.request_for)  # no policy file: still nothing

        write_policy(world, {**ABSTAIN_ONLY, "margin": 0.0})  # a margin must be above 0
        with pytest.raises(ProcessingUnavailableError, match="policy is invalid"):
            library.unit_of_work.read(processing.request_for)


@pytest.mark.parametrize(
    "edit",
    [
        {"match_threshold": 0.1, "margin": 0.01},  # plausible numbers that enable matching
        {"match_threshold": 1.0},  # a cosine of 1 is reachable by an identical face
        {"match_threshold": 0.9, "new_identity_ceiling": 0.5},  # the demo policy
        {"new_identity_ceiling": 0.0},  # a weak score could create an identity
        {"new_identity_ceiling": -0.99},
    ],
)
def test_a_policy_file_that_enables_matching_or_creation_is_refused_whatever_its_numbers(
    world: World, clock: FrozenClock, new_id: SeededUUIDs, edit: dict[str, float]
) -> None:
    install_package(world, clock, new_id)
    write_policy(world, {**ABSTAIN_ONLY, **edit})  # same version name, different numbers
    processing = real_processing(world.settings, package_key=KEY)
    assert processing.prepare is not None
    assert processing.capabilities is not None
    with opened(world, clock, new_id) as library:
        processing.prepare(library)

        with pytest.raises(ProcessingUnavailableError, match="not permitted"):
            library.unit_of_work.read(processing.request_for)

    assert processing.capabilities()["processing_policy"] == "UNAVAILABLE"  # and readiness says so


@pytest.mark.parametrize(
    "edit",
    [
        {"match_threshold": APPROVED["match_threshold"] - 0.01},  # below the approved point
        {"margin": APPROVED["margin"] / 2},
        {"min_detection_score": 0.3},
        {"new_identity_ceiling": 0.0},  # an automatic new identity is not approved
        {"version": "buffalo-l-conservative-provisional-v1"},  # what a measurement writes
    ],
)
def test_an_approved_operating_point_is_admitted_only_exactly(
    world: World, clock: FrozenClock, new_id: SeededUUIDs, edit: dict[str, Any]
) -> None:
    install_package(world, clock, new_id)
    processing = real_processing(world.settings, package_key=KEY)
    assert processing.prepare is not None
    assert processing.capabilities is not None
    with opened(world, clock, new_id) as library:
        processing.prepare(library)
        write_policy(world, APPROVED)
        request = library.unit_of_work.read(processing.request_for)
        assert (
            ProcessingRequestV1.parse(request).decision_policy["match_threshold"]
            == (APPROVED["match_threshold"])
        )
        assert processing.capabilities()["processing_policy"] == "READY"

        write_policy(world, {**APPROVED, **edit})  # read on every request: no restart needed
        with pytest.raises(ProcessingUnavailableError, match="not permitted"):
            library.unit_of_work.read(processing.request_for)
        assert processing.capabilities()["processing_policy"] == "UNAVAILABLE"


def test_a_package_removed_after_start_is_not_used_and_prepare_forgets_it(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    installed = install_package(world, clock, new_id)
    write_policy(world)
    processing = real_processing(world.settings, package_key=KEY)
    assert processing.prepare is not None
    assert processing.capabilities is not None
    with opened(world, clock, new_id) as library:
        processing.prepare(library)
        assert processing.capabilities()["runtime_package"] == "READY"

        (installed / "manifest.json").unlink()

        # No second prepare: the very next command still notices.
        with pytest.raises(ProcessingUnavailableError, match="no longer installed"):
            library.unit_of_work.read(processing.request_for)
        assert processing.capabilities()["runtime_package"] == "UNAVAILABLE"
        forgotten = processing.prepare(library)  # and a fresh start forgets it
        assert forgotten == {"runtime_package": "UNAVAILABLE", "library_packages": "READY"}
        # The catalog says so too: the package's installation record follows the disk.
        with library.session_factory() as session:
            states = [r.state for r in session.scalars(select(RuntimePackageInstallation))]
        assert states == ["MISSING"]
        with pytest.raises(ProcessingUnavailableError, match="is not installed"):
            library.unit_of_work.read(processing.request_for)


def test_a_damaged_package_that_is_not_the_one_we_run_does_not_take_the_library_down(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    install_package(world, clock, new_id)  # the healthy, selected one
    write_policy(world)
    processing = real_processing(world.settings, package_key=KEY)
    assert processing.prepare is not None
    with opened(world, clock, new_id) as library:
        other = package_files(world.folder.parent / "other", manifest_dict("other-package"))
        damaged = library.packages.install(other, {}).path
        (damaged / "models" / "detector.onnx").write_bytes(b"swapped after the install")

        assert processing.prepare(library) == {
            "runtime_package": "READY",
            "library_packages": "READY",
        }  # the library carries on
        assert library.unit_of_work.read(processing.request_for)["schema_version"] == 1


def test_the_selected_package_being_damaged_makes_it_unavailable_not_the_library_failed(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    installed = install_package(world, clock, new_id)
    write_policy(world)
    (installed / "models" / "detector.onnx").write_bytes(b"swapped after the install")
    processing = real_processing(world.settings, package_key=KEY)
    assert processing.prepare is not None
    with opened(world, clock, new_id) as library:
        assert processing.prepare(library) == {
            "runtime_package": "UNAVAILABLE",
            "library_packages": "READY",
        }
        with pytest.raises(ProcessingUnavailableError, match="is not installed"):
            library.unit_of_work.read(processing.request_for)


def test_the_default_package_is_the_reference_model() -> None:
    assert PACKAGE_KEY == "insightface-buffalo-l"


# --- through the application -----------------------------------------------------------------


class FixturePerception:
    """One face per image, always the same vector: stands in for the worker."""

    def __init__(self, plan: PerceptionPlan) -> None:
        self._plan = plan

    def detect(self, pixels: Any) -> Detected:
        box = Detection(0, 0, (0.2, 0.2, 0.8, 0.8), 0.9, None)
        return Detected((box,), self._plan.detector[0])

    def represent(self, pixels: Any, detections: tuple[Detection, ...]) -> Represented:
        vector = np.zeros(self._plan.dimension, dtype="<f4")
        vector[0] = 1.0
        faces = tuple(FaceVector(d.detection_index, vector, "L2_NORMALIZED") for d in detections)
        return Represented(faces, self._plan.embedder[0], ())


class RecordingPool(ClientPool):
    def __init__(self) -> None:
        super().__init__(uuid.uuid4)
        self.closed = 0
        self.asked = 0

    def client_for(self, plan: PerceptionPlan) -> Any:
        self.asked += 1
        return FixturePerception(plan)

    def close(self) -> None:
        self.closed += 1


async def process_and_wait(api: Api, source_id: str) -> dict[str, Any]:
    response = await api.client.post(f"/api/v1/sources/{source_id}/process")
    assert response.status_code == 202, response.text
    run_id = response.json()["id"]
    async with asyncio.timeout(30):
        while True:
            run: dict[str, Any] = (await api.client.get(f"/api/v1/processing-runs/{run_id}")).json()
            if run["state"] == "COMPLETED":
                return run
            assert run["state"] not in ("FAILED", "NOT_RESUMABLE"), run
            await asyncio.sleep(0.02)


def application(world: World, pool: ClientPool) -> Any:
    secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    processing = real_processing(world.settings, package_key=KEY, pool=pool)
    app = create_backend_app(
        secret,
        world.settings,
        processing=processing,
        media_limits=MediaLimits(max_pixels=1_000_000, max_bytes=1_000_000),
    )
    return app, secret


def picture(folder: Path, name: str) -> str:
    folder.mkdir(exist_ok=True)
    path = folder / name
    Image.new("RGB", (8, 6), (10, 20, 30)).save(path, format="PNG")
    return str(path)


async def test_the_real_profile_runs_the_abstain_only_policy_through_the_application(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    install_package(world, clock, new_id)
    write_policy(world)
    pool = RecordingPool()
    app, secret = application(world, pool)

    async with serving(app, secret, world.folder.parent / "files", clock) as api:
        ready = (await api.client.get("/readiness")).json()
        assert ready["state"] == "READY"
        assert ready["capabilities"]["runtime_package"] == "READY"
        assert ready["capabilities"]["processing_policy"] == "READY"
        assert ready["capabilities"]["ml_worker"] == "NOT_STARTED"  # no job has started one yet
        assert ready["capabilities"]["execution_provider"] == "NOT_STARTED"
        assert ready["capabilities"]["provider_fallback"] == "NONE"
        assert ready["capabilities"]["scheduler"] == "READY"

        first = await imported(api, path=picture(world.folder, "a.png"))
        run = await process_and_wait(api, first["id"])
        assert run["policy"] == {
            "calibration_mode": "UNCALIBRATED",
            "decision_policy_version": "buffalo-l-abstain-only-v1",
            "calibrated": False,
            "automatic_matching": False,  # what the screen says: matching disabled
        }
        identities = (await api.client.get("/api/v1/identities")).json()["items"]
        assert len(identities) == 1  # the first face made an identity

        second = await imported(api, path=picture(world.folder, "b.png"))
        await process_and_wait(api, second["id"])
        assert len((await api.client.get("/api/v1/identities")).json()["items"]) == 1
        waiting = await api.client.get(f"/api/v1/sources/{second['id']}/unresolved-faces")
        assert len(waiting.json()["items"]) == 1  # an identical face was not matched
        assert pool.asked >= 2
        assert pool.closed == 0

    assert pool.closed == 1  # the workers are stopped when the application shuts down


async def test_under_the_approved_operating_point_the_same_face_is_matched_automatically(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    install_package(world, clock, new_id)
    write_policy(world, APPROVED)
    app, secret = application(world, RecordingPool())

    async with serving(app, secret, world.folder.parent / "files", clock) as api:
        assert (await api.client.get("/readiness")).json()["capabilities"][
            "processing_policy"
        ] == "READY"
        first = await imported(api, path=picture(world.folder, "a.png"))
        run = await process_and_wait(api, first["id"])
        assert run["policy"]["decision_policy_version"] == APPROVED["version"]
        assert run["policy"]["automatic_matching"] is True  # what the screen says: matching on

        second = await imported(api, path=picture(world.folder, "b.png"))
        await process_and_wait(api, second["id"])
        (identity,) = (await api.client.get("/api/v1/identities")).json()["items"]
        (placed,) = (await api.client.get(f"/api/v1/sources/{second['id']}/occurrences")).json()[
            "items"
        ]
        assert placed["identity_id"] == identity["id"]  # matched, not a second identity
        assert identity["occurrence_count"] == 2
        waiting = await api.client.get(f"/api/v1/sources/{second['id']}/unresolved-faces")
        assert waiting.json()["items"] == []  # nothing left for the owner to resolve


async def test_the_real_profile_without_a_policy_refuses_to_process_and_says_why(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    install_package(world, clock, new_id)  # a package, but no measured policy
    app, secret = application(world, RecordingPool())

    async with serving(app, secret, world.folder.parent / "files", clock) as api:
        source = await imported(api, path=picture(world.folder, "a.png"))
        refused = await api.client.post(f"/api/v1/sources/{source['id']}/process")

        assert refused.status_code == 503
        assert refused.json()["error"]["code"] == "PROCESSING_UNAVAILABLE"
        ready = (await api.client.get("/readiness")).json()
        assert ready["capabilities"]["runtime_package"] == "READY"
        assert ready["capabilities"]["processing_policy"] == "UNAVAILABLE"  # and readiness says so


async def test_the_real_profile_without_the_package_is_degraded_and_unavailable(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    write_policy(world)  # a policy, but nothing installed
    app, secret = application(world, RecordingPool())

    async with serving(app, secret, world.folder.parent / "files", clock) as api:
        ready = (await api.client.get("/readiness")).json()

        assert ready["state"] == "DEGRADED"
        assert ready["capabilities"]["runtime_package"] == "UNAVAILABLE"
        assert ready["capabilities"]["processing_policy"] == "READY"  # the policy is not the gap


async def test_a_failing_close_still_releases_the_library(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    class Failing(RecordingPool):
        def close(self) -> None:
            raise RuntimeError("a worker would not stop")

    install_package(world, clock, new_id)
    write_policy(world)
    app, secret = application(world, Failing())

    with pytest.raises(RuntimeError, match="would not stop"):
        async with serving(app, secret, world.folder.parent / "files", clock):
            pass

    with opened(world, clock, new_id) as again:  # the library lock was released: it opens again
        assert again.unit_of_work is not None


async def test_a_scheduler_that_will_not_drain_still_stops_the_workers_and_frees_the_library(
    world: World, clock: FrozenClock, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuses(_self: Any) -> None:
        raise RuntimeError("the drain failed")

    monkeypatch.setattr(SchedulerService, "stop", refuses)
    install_package(world, clock, new_id)
    write_policy(world)
    pool = RecordingPool()
    app, secret = application(world, pool)

    with pytest.raises(RuntimeError, match="the drain failed"):
        async with serving(app, secret, world.folder.parent / "files", clock):
            pass

    assert pool.closed == 1  # the workers were still stopped
    with opened(world, clock, new_id) as again:  # and the library lock was released
        assert again.unit_of_work is not None


def test_the_profile_reports_the_packages_the_librarys_own_vectors_need(
    world: World, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    installed = install_package(world, clock, new_id)
    write_policy(world)
    processing = real_processing(world.settings, package_key=KEY)
    assert processing.prepare is not None
    assert processing.capabilities is not None
    assert processing.dependencies is not None
    with opened(world, clock, new_id) as library:
        assert processing.prepare(library) == {
            "runtime_package": "READY",
            "library_packages": "READY",
        }
        with library.session_factory() as session:
            space = session.scalars(select(RepresentationSpace)).one()
            build = ModelFactory(session, clock, new_id)
            build.representation(representation_space_id=space.id, state="ACTIVE", ann_key=1)
            session.commit()
        assert processing.dependencies() == []

        shutil.rmtree(installed)  # the package that made the vectors leaves this machine

        # The next start sweeps the catalog and says so: the app opens DEGRADED, naming the package.
        assert processing.prepare(library) == {
            "runtime_package": "UNAVAILABLE",
            "library_packages": "UNAVAILABLE",
        }
        assert processing.dependencies() == [f"{KEY} 1.0.0"]
        assert processing.capabilities()["library_packages"] == "UNAVAILABLE"


def test_the_backends_readiness_carries_the_dependencies_the_profile_reports(
    world: World,
) -> None:
    processing = ProcessingSettings(
        client_for=lambda _plan: None,
        request_for=lambda _session: {},
        max_pixels=1,
        recognition_k=1,
        lease_for=timedelta(minutes=1),
        idle_seconds=1.0,
        owner="test",
        dependencies=lambda: [f"{KEY} 1.0.0"],
    )
    backend = Backend(world.settings, processing)

    assert backend.readiness().missing_dependencies == (f"{KEY} 1.0.0",)
    assert Backend(world.settings).readiness().missing_dependencies == ()  # nothing configured


# --- a failed activation keeps the configuration usable (TST-082) -----------------------------

INSTALL = "/api/v1/runtime/models/install"


def upgrade_source(world: World, name: str, *, damaged: bool = False) -> Path:
    """The installed package again with a DirectML variant per export: what an install offers a
    machine whose package predates those variants (replaced in place, `RuntimePackageStore._swap`).
    `damaged`: one file has other bytes than its manifest says."""
    manifest = manifest_dict(KEY)
    manifest["variants"] += [
        dict(
            v,
            provider="DmlExecutionProvider",
            device_kind="GPU",
            variant_key=f"{v['variant_key']}-dml",
        )
        for v in manifest["variants"]
    ]
    source = package_files(world.folder.parent / name, manifest)
    if damaged:
        export = manifest["exports"][0]
        (source / export["file"]).write_bytes(b"x" * export["size_bytes"])
    return source


def roots_of(world: World) -> StorageRoots:
    return StorageRoots(world.settings.library_root, world.settings.local_state_root)


@pytest.fixture
def fixture_models(monkeypatch: pytest.MonkeyPatch) -> None:
    """The install route takes a ready package folder (the fixture package) instead of looking
    for the two real model files; the store, the route, `prepare` and readiness are real."""
    monkeypatch.setattr(
        "backend.api.routes.runtime_models.install_models",
        lambda path, store, *, allow_fixture: store.install(path, {}),
    )


def registered_providers(api: Api) -> set[str]:
    """The providers of the variants the library's catalog has registered."""
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        return set(session.scalars(select(RuntimeVariant.provider)))


async def processes(api: Api, world: World, name: str) -> None:
    source = await imported(api, path=picture(world.folder, name))
    assert (await process_and_wait(api, source["id"]))["state"] == "COMPLETED"


async def test_an_upgrade_of_the_models_is_activated_and_processing_goes_on(
    world: World, clock: FrozenClock, new_id: SeededUUIDs, fixture_models: None
) -> None:
    """The control for the two tests below: the same request succeeds when nothing is wrong."""
    install_package(world, clock, new_id)
    write_policy(world)
    app, secret = application(world, RecordingPool())

    async with serving(app, secret, world.folder.parent / "files", clock) as api:
        await processes(api, world, "a.png")
        source = upgrade_source(world, "upgrade")
        response = await api.client.post(INSTALL, json={"path": str(source)})

        assert response.status_code == 201, response.text
        package = RuntimePackageStore(roots_of(world), new_id=new_id).get(KEY)
        assert package is not None
        assert len(package.manifest.variants) == 4
        ready = (await api.client.get("/readiness")).json()
        assert (ready["state"], ready["capabilities"]["runtime_package"]) == ("READY", "READY")
        assert registered_providers(api) == {"CPUExecutionProvider", "DmlExecutionProvider"}
        await processes(api, world, "b.png")


@pytest.mark.parametrize("failure", ["damaged", "cannot_publish"])
async def test_a_failed_activation_leaves_the_installed_models_and_the_application_working(
    world: World,
    clock: FrozenClock,
    new_id: SeededUUIDs,
    fixture_models: None,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    installed = install_package(world, clock, new_id)
    write_policy(world)
    before = (installed / "manifest.json").read_bytes()
    roots = roots_of(world)
    app, secret = application(world, RecordingPool())
    rename = os.rename
    failed: list[str] = []

    def the_new_package_cannot_move_into_place(src: Any, dst: Any) -> None:
        if not failed and Path(dst) == installed and Path(src).parent == roots.installation:
            failed.append(str(src))  # (the old package has just been moved aside)
            raise PermissionError("in use")
        rename(src, dst)

    async with serving(app, secret, world.folder.parent / "files", clock) as api:
        await processes(api, world, "a.png")
        source = upgrade_source(world, "upgrade", damaged=failure == "damaged")
        with monkeypatch.context() as patch:
            if failure == "cannot_publish":
                patch.setattr(os, "rename", the_new_package_cannot_move_into_place)
            response = await api.client.post(INSTALL, json={"path": str(source)})

        error(response, 400, "MODEL_SOURCE_INVALID")
        assert bool(failed) == (failure == "cannot_publish")
        assert (installed / "manifest.json").read_bytes() == before  # the previous package, whole
        assert RuntimePackageStore(roots, new_id=new_id).verify(KEY) == []
        assert list(roots.installation.iterdir()) == []  # nothing half-installed is left
        ready = (await api.client.get("/readiness")).json()
        assert (ready["state"], ready["capabilities"]["runtime_package"]) == ("READY", "READY")
        assert registered_providers(api) == {"CPUExecutionProvider"}  # nothing new was activated
        await processes(api, world, "b.png")  # the configuration that worked still works


async def test_when_the_old_models_cannot_be_put_back_either_the_next_start_recovers_them(
    world: World,
    clock: FrozenClock,
    new_id: SeededUUIDs,
    fixture_models: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The limit of the rollback: if the new package cannot move into place and the old one cannot
    be moved back (both locked), nothing is published until the next start. The request is still
    refused cleanly, the application says the models are unavailable (it does not pretend), the old
    package is kept whole in the installation folder, and the next start publishes it again."""
    installed = install_package(world, clock, new_id)
    write_policy(world)
    before = (installed / "manifest.json").read_bytes()
    roots = roots_of(world)
    rename = os.rename

    def nothing_moves_into_place(src: Any, dst: Any) -> None:
        if Path(dst) == installed:
            raise PermissionError("in use")
        rename(src, dst)

    app, secret = application(world, RecordingPool())
    async with serving(app, secret, world.folder.parent / "files", clock) as api:
        await processes(api, world, "a.png")
        with monkeypatch.context() as patch:
            patch.setattr(os, "rename", nothing_moves_into_place)
            source = upgrade_source(world, "upgrade")
            response = await api.client.post(INSTALL, json={"path": str(source)})

        error(response, 400, "MODEL_SOURCE_INVALID")
        ready = (await api.client.get("/readiness")).json()
        assert (ready["state"], ready["capabilities"]["runtime_package"]) == (
            "DEGRADED",
            "UNAVAILABLE",
        )
        [kept] = list(roots.installation.iterdir())  # the old package, moved aside and whole
        assert (kept / "manifest.json").read_bytes() == before

    app, secret = application(world, RecordingPool())  # the next start
    async with serving(app, secret, world.folder.parent / "again", clock) as api:
        ready = (await api.client.get("/readiness")).json()
        assert (ready["state"], ready["capabilities"]["runtime_package"]) == ("READY", "READY")
        assert (installed / "manifest.json").read_bytes() == before
        assert RuntimePackageStore(roots, new_id=new_id).verify(KEY) == []
        assert list(roots.installation.iterdir()) == []
        await processes(api, world, "b.png")


class Killed(BaseException):
    """The process died here: no cleanup code runs, as when it is killed."""


@pytest.mark.parametrize("step", ["retired", "published"])
async def test_an_activation_killed_half_way_still_starts_and_processes(
    world: World, clock: FrozenClock, new_id: SeededUUIDs, step: str
) -> None:
    """Between the two moves of an upgrade nothing is published under the key; the next start
    recovers one complete package (the old or the new) and the application works."""
    install_package(world, clock, new_id)
    write_policy(world)
    roots = roots_of(world)

    def die(at: str) -> None:
        if at == step:
            raise Killed(at)

    with pytest.raises(Killed):
        RuntimePackageStore(roots, new_id=new_id, checkpoint=die).install(
            upgrade_source(world, "upgrade"), {}
        )
    app, secret = application(world, RecordingPool())

    async with serving(app, secret, world.folder.parent / "files", clock) as api:
        ready = (await api.client.get("/readiness")).json()
        assert (ready["state"], ready["capabilities"]["runtime_package"]) == ("READY", "READY")
        store = RuntimePackageStore(roots, new_id=new_id)
        package = store.get(KEY)
        assert package is not None
        assert len(package.manifest.variants) in (2, 4)
        assert store.verify(KEY) == []
        assert list(roots.installation.iterdir()) == []
        await processes(api, world, "a.png")


@pytest.mark.parametrize("step", ["staged", "copied", "marked", "retired", "published"])
async def test_a_process_killed_during_upgrade_recovers_without_losing_identity(
    world: World, clock: FrozenClock, new_id: SeededUUIDs, step: str
) -> None:
    install_package(world, clock, new_id)
    write_policy(world)
    before_policy = world.policy_file.read_bytes()
    app, secret = application(world, RecordingPool())
    async with serving(app, secret, world.folder.parent / "before", clock) as api:
        await processes(api, world, "before.png")
        identities = (await api.client.get("/api/v1/identities")).json()["items"]
        assert identities
        before_ids = {item["id"] for item in identities}

    source = upgrade_source(world, "killed-upgrade")
    roots = roots_of(world)
    script = "\n".join(
        [
            "import sys, uuid",
            "from pathlib import Path",
            "from backend.app.runtime.package_store import RuntimePackageStore",
            "from backend.infrastructure.storage.layout import StorageRoots",
            "from backend.infrastructure.storage.library_lock import LibraryLock",
            "library, state, source, stop_at = sys.argv[1:]",
            "roots = StorageRoots(Path(library), Path(state))",
            "def gate(step):",
            "    if step == stop_at:",
            "        print('ready', flush=True)",
            "        sys.stdin.read(1)",
            "with LibraryLock(Path(library)):",
            "    store = RuntimePackageStore(roots, new_id=uuid.uuid4, checkpoint=gate)",
            "    store.install(Path(source), {})",
        ]
    )
    child = start_until(
        script, str(roots.library_root), str(roots.local_state_root), str(source), step,
        ready="ready",
    )  # fmt: skip
    try:
        kill_tree(child)
    finally:
        close_streams(child)
    acquire_soon(roots.library_root)

    app, secret = application(world, RecordingPool())
    async with serving(app, secret, world.folder.parent / "after", clock) as api:
        readiness = (await api.client.get("/readiness")).json()
        assert readiness["capabilities"]["runtime_package"] == "READY"
        after = (await api.client.get("/api/v1/identities")).json()["items"]
        assert {item["id"] for item in after} == before_ids
        assert world.policy_file.read_bytes() == before_policy
        store = RuntimePackageStore(roots, new_id=new_id)
        assert store.verify(KEY) == []
        assert len(store.get(KEY).manifest.variants) in (2, 4)  # type: ignore[union-attr]
        await processes(api, world, "after.png")
    acquire_soon(roots.library_root)
    assert not list(roots.installation.iterdir())
