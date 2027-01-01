import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from hypothesis import settings

from backend.infrastructure.resources.shared_memory import OwnedSegment

pytest_plugins = [
    "tests.fixtures.deterministic",
    "tests.fixtures.persistence",
    "tests.factories.models",
    "tests.fixtures.pipeline",
    "tests.fixtures.api",
]

# Deterministic in CI so a failure reproduces locally; randomised exploration otherwise.
settings.register_profile("ci", derandomize=True, deadline=None, print_blob=True)
settings.register_profile("dev", deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))

# Every variable Windows/Python uses to locate per-user data. Pointing them at a sandbox means
# code that resolves %LOCALAPPDATA%/<App>, %APPDATA% or Path.home() can never reach real data.
USER_DATA_ENV_VARS = ("LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME")

# tests/<directory>/ -> marker applied to every test collected from it.
DIRECTORY_MARKERS = {
    "unit": "unit",
    "contracts": "contract",  # directory name per IMPLEMENTATION_ARCHITECTURE.md §24
    "property": "property",
    "integration": "integration",
    "recovery": "recovery",
    "security": "security",
    "concurrency": "concurrency",
    "e2e": "e2e",
}


@pytest.fixture(scope="session", autouse=True)
def sandbox_user_data(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Session-scoped (not per-test) so Hypothesis' function-scoped-fixture check stays quiet."""
    home = tmp_path_factory.mktemp("user-home")
    with pytest.MonkeyPatch.context() as mp:
        for name in USER_DATA_ENV_VARS:
            mp.setenv(name, str(home))
        yield home


@pytest.fixture(scope="session", autouse=True)
def shared_memory_of_its_own() -> Iterator[None]:
    """Windows has one set of shared-memory names for the whole machine, and the seeded ids that
    name the segments are the same in every process of a parallel run (`pytest -n`)."""
    worker = int(os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw"))
    create = OwnedSegment.__init__

    def create_apart(
        self: OwnedSegment,
        dtype: str,
        shape: tuple[int, ...],
        *,
        new_id: Callable[[], uuid.UUID],
        readonly: bool = True,
    ) -> None:
        def apart() -> uuid.UUID:
            return uuid.UUID(int=new_id().int ^ worker)

        create(self, dtype, shape, new_id=apart, readonly=readonly)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(OwnedSegment, "__init__", create_apart)
        yield


@pytest.hookimpl(tryfirst=True)  # must mark items before `-m` deselection runs
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    tests_root = Path(__file__).parent
    for item in items:
        relative = Path(item.path).relative_to(tests_root)
        marker = DIRECTORY_MARKERS.get(relative.parts[0])
        if marker:
            item.add_marker(marker)
