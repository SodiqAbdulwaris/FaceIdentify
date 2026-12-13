"""Reading and installing the face models through the API (M8 step 5, R6)."""

import asyncio
import dataclasses
import hashlib
import io
import json
import tempfile
import threading
import zipfile
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal

import httpx
import pytest

from backend.api.library_profile import LibraryProfile
from backend.api.routes import runtime_models
from backend.api.startup import ProcessingSettings
from backend.app.runtime import model_download, model_install
from backend.app.runtime.package_store import InvalidPackageError, PackageExistsError
from tests.fixtures.api import Api, error
from tests.fixtures.onnx_models import detector_model, embedder_model

MODELS = "/api/v1/runtime/models"
DETECTOR, EMBEDDER = (known.name for known in model_install.KNOWN_FILES)


class BytesStream(httpx.AsyncByteStream):
    def __init__(self, content: bytes) -> None:
        self.content = content

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.content


@pytest.fixture
def downloaded(tmp_path: Path) -> Path:
    """Small stand-in models under the real names, as if the user had unpacked the download."""
    folder = tmp_path / "downloaded"
    folder.mkdir()
    (folder / DETECTOR).write_bytes(detector_model(()))
    (folder / EMBEDDER).write_bytes(embedder_model(dimension=512))
    return folder


@pytest.fixture
def trusted(downloaded: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The table says the stand-ins are the selected models (real weights are never in a test)."""
    table = tuple(
        dataclasses.replace(
            known,
            size_bytes=(downloaded / known.name).stat().st_size,
            sha256=hashlib.sha256((downloaded / known.name).read_bytes()).hexdigest(),
        )
        for known in model_install.KNOWN_FILES
    )
    monkeypatch.setattr(model_install, "KNOWN_FILES", table)


async def test_the_table_and_the_licence_are_shown_before_anything_is_installed(api: Api) -> None:
    state = (await api.client.get(MODELS)).json()

    assert state["installed"] is False
    assert state["package_key"] == "insightface-buffalo-l"
    assert "non-commercial" in state["licence"]
    assert [file["name"] for file in state["files"]] == [DETECTOR, EMBEDDER]
    assert all(len(file["sha256"]) == 64 for file in state["files"])


def fake_download(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        model_download,
        "_client",
        lambda: httpx.AsyncClient(transport=transport, follow_redirects=False),
    )


async def test_model_download_client_does_not_use_environment_proxies() -> None:
    async with model_download._client() as client:
        assert client.trust_env is False
        assert client.follow_redirects is False


async def test_download_requires_confirmation_before_network(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("network must not be contacted")

    monkeypatch.setattr(model_download, "_client", forbidden)
    for body in ({}, {"accept_research_terms": False}, {"accept_research_terms": 1}):
        assert (await api.client.post(f"{MODELS}/download", json=body)).status_code == 422


async def test_download_progress_tracks_transfer_failure_and_retry(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    progress_url = f"{MODELS}/download/progress"
    assert (await api.client.get(progress_url)).json()["phase"] == "idle"
    received = asyncio.Event()
    release = asyncio.Event()

    class PausedBody(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b"a" * 65536
            received.set()
            await release.wait()

    monkeypatch.setattr(model_download, "SIZE", 100000)
    fake_download(monkeypatch, lambda _: httpx.Response(200, stream=PausedBody()))
    request = asyncio.create_task(
        api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    )
    await asyncio.wait_for(received.wait(), 5)
    assert (await api.client.get(progress_url)).json() == {
        "phase": "downloading",
        "received_bytes": 65536,
        "total_bytes": 100000,
    }
    release.set()
    error(await request, 400, "MODEL_DOWNLOAD_FAILED")
    assert (await api.client.get(progress_url)).json()["phase"] == "failed"

    received.clear()
    release.clear()
    retry = asyncio.create_task(
        api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    )
    await asyncio.wait_for(received.wait(), 5)
    assert (await api.client.get(progress_url)).json()["received_bytes"] == 65536
    release.set()
    error(await retry, 400, "MODEL_DOWNLOAD_FAILED")


async def test_download_retry_succeeds_after_connection_failure(
    api: Api, downloaded: Path, trusted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name in (DETECTOR, EMBEDDER):
            archive.writestr(name, (downloaded / name).read_bytes())
    payload = data.getvalue()
    monkeypatch.setattr(model_download, "SIZE", len(payload))
    monkeypatch.setattr(model_download, "SHA256", hashlib.sha256(payload).hexdigest())
    calls = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(200, stream=BytesStream(payload))

    fake_download(monkeypatch, respond)
    request = {"accept_research_terms": True}
    error(await api.client.post(f"{MODELS}/download", json=request), 400, "MODEL_DOWNLOAD_FAILED")
    assert (await api.client.get(f"{MODELS}/download/progress")).json()["phase"] == "failed"
    assert (await api.client.get(MODELS)).json()["installed"] is False

    retry = await api.client.post(f"{MODELS}/download", json=request)
    assert retry.status_code == 201, retry.text
    assert retry.json()["installed"] is True
    assert (await api.client.get(f"{MODELS}/download/progress")).json()["phase"] == "completed"
    assert calls == 2


async def test_local_import_clears_previous_download_failure(
    api: Api, downloaded: Path, trusted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_download(monkeypatch, lambda _: httpx.Response(500))
    error(
        await api.client.post(f"{MODELS}/download", json={"accept_research_terms": True}),
        400,
        "MODEL_DOWNLOAD_FAILED",
    )
    assert (await api.client.get(f"{MODELS}/download/progress")).json()["phase"] == "failed"
    assert (
        await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})
    ).status_code == 201
    assert (await api.client.get(f"{MODELS}/download/progress")).json()["phase"] == "idle"


async def test_cancelled_import_clears_failure_after_install_finishes(
    api: Api, downloaded: Path, trusted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_download(monkeypatch, lambda _: httpx.Response(500))
    error(
        await api.client.post(f"{MODELS}/download", json={"accept_research_terms": True}),
        400,
        "MODEL_DOWNLOAD_FAILED",
    )
    entered = threading.Event()
    release = threading.Event()
    original_install = model_install.install_models

    def paused_install(*args: Any, **kwargs: Any) -> Any:
        entered.set()
        assert release.wait(5)
        return original_install(*args, **kwargs)

    monkeypatch.setattr(runtime_models, "install_models", paused_install)
    request = asyncio.create_task(
        api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})
    )
    assert await asyncio.to_thread(entered.wait, 5)
    request.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await request
    assert (await api.client.get(MODELS)).json()["installed"] is True
    assert (await api.client.get(f"{MODELS}/download/progress")).json()["phase"] == "idle"


async def test_shutdown_waits_for_cancelled_local_import(
    api: Api, downloaded: Path, trusted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = threading.Event()
    release = threading.Event()
    stopping = asyncio.Event()
    original_install = model_install.install_models
    original_stop = api.backend.model_downloads.stop

    def paused_install(*args: Any, **kwargs: Any) -> Any:
        entered.set()
        assert release.wait(5)
        return original_install(*args, **kwargs)

    def stop() -> None:
        original_stop()
        stopping.set()

    monkeypatch.setattr(runtime_models, "install_models", paused_install)
    monkeypatch.setattr(api.backend.model_downloads, "stop", stop)
    request = asyncio.create_task(
        api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})
    )
    assert await asyncio.to_thread(entered.wait, 5)
    request.cancel()
    shutdown = asyncio.create_task(api.backend._shutdown())
    await asyncio.wait_for(stopping.wait(), 5)
    assert api.backend.library is not None
    assert not shutdown.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await request
    await asyncio.wait_for(shutdown, 5)
    assert api.backend.library is None


async def test_cancelled_import_worker_returns_internal_error(
    api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cancelled(*args: object, **kwargs: object) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(runtime_models, "install_models", cancelled)
    response = await api.client.post(f"{MODELS}/install", json={"path": str(tmp_path)})
    error(response, 500, "INTERNAL_ERROR")


async def test_shutdown_cancels_download_waiting_for_local_import(
    api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = threading.Event()
    release = threading.Event()
    waiting = asyncio.Event()

    class ObservedLock(asyncio.Lock):
        async def acquire(self) -> Literal[True]:
            if self.locked():
                waiting.set()
            return await super().acquire()

    def paused_import(*args: object, **kwargs: object) -> None:
        entered.set()
        assert release.wait(5)

    monkeypatch.setattr(api.backend.model_downloads, "installation_lock", ObservedLock())
    monkeypatch.setattr(runtime_models, "install_models", paused_import)
    imported = asyncio.create_task(
        api.client.post(f"{MODELS}/install", json={"path": str(tmp_path)})
    )
    assert await asyncio.to_thread(entered.wait, 5)
    download = asyncio.create_task(
        api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    )
    await asyncio.wait_for(waiting.wait(), 5)
    api.backend.model_downloads.stop()
    error(await download, 400, "MODEL_DOWNLOAD_FAILED")
    assert (await api.client.get(f"{MODELS}/download/progress")).json()["phase"] == "failed"
    release.set()
    assert (await imported).status_code == 201


async def test_confirmed_download_verifies_and_installs_synthetic_models(
    api: Api, downloaded: Path, trusted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name in (DETECTOR, EMBEDDER):
            archive.writestr(name, (downloaded / name).read_bytes())
    payload = data.getvalue()
    monkeypatch.setattr(model_download, "SIZE", len(payload))
    monkeypatch.setattr(model_download, "SHA256", hashlib.sha256(payload).hexdigest())
    fake_download(monkeypatch, lambda _: httpx.Response(200, stream=BytesStream(payload)))
    response = await api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    assert response.status_code == 201, response.text
    assert response.json()["installed"] is True


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/file",
        "https://example.invalid/file",
        "https://github.com:bad/file",
        "https://user@github.com/file",
        "https://github.com:444/file",
    ],
)
def test_download_rejects_unapproved_redirects(url: str) -> None:
    with pytest.raises(model_download.ModelDownloadError, match="unapproved"):
        model_download._validate_url(url)
    assert model_download._validate_url("https://release-assets.githubusercontent.com/file")


@pytest.mark.parametrize(
    "case",
    [
        "too_large",
        "truncated",
        "bad_hash",
        "offline",
        "bad_redirect",
        "no_location",
        "redirect_loop",
    ],
)
async def test_download_failures_leave_the_package_uninstalled(
    api: Api, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    payload = b"synthetic"
    monkeypatch.setattr(model_download, "SIZE", len(payload) + (1 if case == "truncated" else 0))
    if case == "too_large":
        monkeypatch.setattr(model_download, "SIZE", 1)

    def respond(request: httpx.Request) -> httpx.Response:
        if case == "offline":
            raise httpx.ConnectError("offline", request=request)
        if case == "bad_redirect":
            return httpx.Response(302, headers={"location": "https://example.invalid/file"})
        if case == "no_location":
            return httpx.Response(302)
        if case == "redirect_loop":
            return httpx.Response(302, headers={"location": "/another"})
        return httpx.Response(200, stream=BytesStream(payload))

    fake_download(monkeypatch, respond)
    response = await api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    error(response, 400, "MODEL_DOWNLOAD_FAILED")
    assert (await api.client.get(MODELS)).json()["installed"] is False


async def test_download_deadline_cancels_a_stalled_response(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = asyncio.Event()
    never = asyncio.Event()

    async def stalled(_: httpx.Request) -> httpx.Response:
        entered.set()
        await never.wait()
        raise AssertionError("unreachable")

    fake_download(monkeypatch, stalled)
    monkeypatch.setattr(model_download, "MAX_SECONDS", 0.2)
    request = asyncio.create_task(
        api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    )
    await asyncio.wait_for(entered.wait(), 5)
    response = await asyncio.wait_for(request, 5)
    error(response, 400, "MODEL_DOWNLOAD_FAILED")
    assert (await api.client.get(MODELS)).json()["installed"] is False


async def test_download_deadline_cancels_a_stalled_body(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = asyncio.Event()
    never = asyncio.Event()

    class StalledBody(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b"x"
            entered.set()
            await never.wait()

    fake_download(monkeypatch, lambda _: httpx.Response(200, stream=StalledBody()))
    monkeypatch.setattr(model_download, "MAX_SECONDS", 0.2)
    request = asyncio.create_task(
        api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    )
    await asyncio.wait_for(entered.wait(), 5)
    response = await asyncio.wait_for(request, 5)
    error(response, 400, "MODEL_DOWNLOAD_FAILED")
    assert (await api.client.get(MODELS)).json()["installed"] is False


async def test_another_download_is_refused_and_shutdown_cancels_the_first(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = asyncio.Event()
    never = asyncio.Event()

    async def stalled(_: httpx.Request) -> httpx.Response:
        entered.set()
        await never.wait()
        raise AssertionError("unreachable")

    fake_download(monkeypatch, stalled)
    first = asyncio.create_task(
        api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    )
    await asyncio.wait_for(entered.wait(), 5)
    second = await api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    error(second, 400, "MODEL_DOWNLOAD_FAILED")
    api.backend.model_downloads.stop()
    stopped = await asyncio.wait_for(first, 5)
    error(stopped, 400, "MODEL_DOWNLOAD_FAILED")
    after_shutdown = await api.client.post(
        f"{MODELS}/download", json={"accept_research_terms": True}
    )
    error(after_shutdown, 400, "MODEL_DOWNLOAD_FAILED")


async def test_shutdown_drains_installation_even_after_client_disconnect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager = model_download.ModelDownloads()
    entered = threading.Event()
    release = threading.Event()
    closing = asyncio.Event()
    prepared: list[bool] = []

    async def fetch(path: Path, progress: Callable[[int], None]) -> None:
        path.write_bytes(b"synthetic")

    def install(*args: object, **kwargs: object) -> Any:
        entered.set()
        assert release.wait(5)
        return object()

    monkeypatch.setattr(model_download, "_fetch", fetch)
    monkeypatch.setattr(model_download, "install_models", install)
    store: Any = SimpleNamespace(root=tmp_path / "runtime" / "packages")
    request = asyncio.create_task(manager.start(store, lambda: prepared.append(True)))
    assert await asyncio.to_thread(entered.wait, 5)
    assert manager.phase == "verifying_installing"
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request

    async def shutdown() -> None:
        manager.stop()
        closing.set()
        await manager.close()

    closed = asyncio.create_task(shutdown())
    await asyncio.wait_for(closing.wait(), 5)
    assert not closed.done()
    release.set()
    await asyncio.wait_for(closed, 5)
    assert prepared == [True]
    assert str(manager.phase) == "completed"


async def test_backend_keeps_library_open_until_model_install_finishes(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = threading.Event()
    release = threading.Event()
    stopping = asyncio.Event()

    async def fetch(path: Path, progress: Callable[[int], None]) -> None:
        path.write_bytes(b"synthetic")

    def install(*args: object, **kwargs: object) -> Any:
        entered.set()
        assert release.wait(5)
        return object()

    original_stop = api.backend.model_downloads.stop

    def library_open() -> bool:
        return api.backend.library is not None

    def stop() -> None:
        original_stop()
        stopping.set()

    monkeypatch.setattr(model_download, "_fetch", fetch)
    monkeypatch.setattr(model_download, "install_models", install)
    monkeypatch.setattr(api.backend.model_downloads, "stop", stop)
    request = asyncio.create_task(
        api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    )
    assert await asyncio.to_thread(entered.wait, 5)
    shutdown = asyncio.create_task(api.backend._shutdown())
    await asyncio.wait_for(stopping.wait(), 5)
    assert library_open()
    assert not shutdown.done()
    release.set()
    await asyncio.wait_for(shutdown, 5)
    assert not library_open()
    response = await asyncio.wait_for(request, 5)
    assert response.status_code == 201


async def test_import_waits_for_download_installation(
    api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = threading.Event()
    waiting = asyncio.Event()
    release = threading.Event()
    order: list[str] = []

    class ObservedLock(asyncio.Lock):
        async def acquire(self) -> Literal[True]:
            if self.locked():
                waiting.set()
            return await super().acquire()

    async def fetch(path: Path, progress: Callable[[int], None]) -> None:
        path.write_bytes(b"synthetic")

    def download_install(*args: object, **kwargs: object) -> Any:
        order.append("download started")
        entered.set()
        assert release.wait(5)
        order.append("download finished")
        return object()

    def local_install(*args: object, **kwargs: object) -> None:
        order.append("local import")

    monkeypatch.setattr(api.backend.model_downloads, "installation_lock", ObservedLock())
    monkeypatch.setattr(model_download, "_fetch", fetch)
    monkeypatch.setattr(model_download, "install_models", download_install)
    monkeypatch.setattr(runtime_models, "install_models", local_install)
    download = asyncio.create_task(
        api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    )
    assert await asyncio.to_thread(entered.wait, 5)
    imported = asyncio.create_task(
        api.client.post(f"{MODELS}/install", json={"path": str(tmp_path)})
    )
    await asyncio.wait_for(waiting.wait(), 5)
    assert order == ["download started"]
    release.set()
    assert (await download).status_code == 201
    assert (await imported).status_code == 201
    assert order == ["download started", "download finished", "local import"]


async def test_import_waits_for_failed_transfer_and_clears_failure(
    api: Api, downloaded: Path, trusted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = asyncio.Event()
    release = asyncio.Event()
    waiting = asyncio.Event()

    class ObservedLock(asyncio.Lock):
        async def acquire(self) -> Literal[True]:
            if self.locked():
                waiting.set()
            return await super().acquire()

    async def fail(path: Path, progress: Callable[[int], None]) -> None:
        entered.set()
        await release.wait()
        raise model_download.ModelDownloadError("synthetic failure")

    monkeypatch.setattr(api.backend.model_downloads, "installation_lock", ObservedLock())
    monkeypatch.setattr(model_download, "_fetch", fail)
    download = asyncio.create_task(
        api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    )
    await asyncio.wait_for(entered.wait(), 5)
    imported = asyncio.create_task(
        api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})
    )
    await asyncio.wait_for(waiting.wait(), 5)
    assert not imported.done()
    release.set()
    error(await download, 400, "MODEL_DOWNLOAD_FAILED")
    assert (await imported).status_code == 201
    assert (await api.client.get(f"{MODELS}/download/progress")).json()["phase"] == "idle"


async def test_cleanup_failure_is_not_reported_as_completed(
    api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class BrokenCleanup:
        def __init__(self, **kwargs: object) -> None:
            pass

        def __enter__(self) -> str:
            return str(tmp_path)

        def __exit__(self, *args: object) -> None:
            raise OSError("synthetic cleanup failure")

    async def fetch(path: Path, progress: Callable[[int], None]) -> None:
        path.write_bytes(b"synthetic")

    monkeypatch.setattr(tempfile, "TemporaryDirectory", BrokenCleanup)
    monkeypatch.setattr(model_download, "_fetch", fetch)
    monkeypatch.setattr(model_download, "install_models", lambda *args, **kwargs: object())
    error(
        await api.client.post(f"{MODELS}/download", json={"accept_research_terms": True}),
        400,
        "MODEL_DOWNLOAD_FAILED",
    )
    assert (await api.client.get(f"{MODELS}/download/progress")).json()["phase"] == "failed"


async def test_download_does_not_replace_a_different_installed_package(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def conflict(*args: object, **kwargs: object) -> None:
        raise PackageExistsError("different package")

    monkeypatch.setattr(api.backend.model_downloads, "start", conflict)
    response = await api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    error(response, 409, "MODELS_ALREADY_INSTALLED")


async def test_download_refreshes_runtime_after_installation(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def finish(_store: object, callback: Any) -> None:
        callback()

    monkeypatch.setattr(api.backend.model_downloads, "start", finish)
    api.backend.processing = dataclasses.replace(
        _processing(api, LibraryProfile.REAL), prepare=lambda _: {"runtime_package": "READY"}
    )
    response = await api.client.post(f"{MODELS}/download", json={"accept_research_terms": True})
    assert response.status_code == 201
    assert api.backend.capabilities["runtime_package"] == "READY"


async def test_models_that_match_the_table_are_installed(
    api: Api, downloaded: Path, trusted: None
) -> None:
    response = await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})

    assert response.status_code == 201, response.text
    assert response.json()["installed"] is True
    assert (await api.client.get(MODELS)).json()["installed"] is True
    again = await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})
    assert again.status_code == 201  # the same models again change nothing


async def test_a_file_that_is_not_the_selected_model_is_refused_with_the_reason(
    api: Api, downloaded: Path
) -> None:
    response = await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})

    refused = error(response, 400, "MODEL_SOURCE_INVALID")
    assert DETECTOR in refused["message"]
    assert (await api.client.get(MODELS)).json()["installed"] is False


async def test_a_relative_path_is_not_a_request(api: Api) -> None:
    response = await api.client.post(f"{MODELS}/install", json={"path": "downloaded"})

    assert response.status_code == 422


async def test_different_models_under_the_same_key_are_a_conflict(
    api: Api, downloaded: Path, trusted: None
) -> None:
    await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})
    (downloaded / EMBEDDER).write_bytes(embedder_model(dimension=512) + b"\x00")
    (downloaded / "fixture.json").write_text(json.dumps({"fixture": True}), encoding="utf-8")
    api.backend.processing = _processing(api, LibraryProfile.DEVELOPMENT)

    response = await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})

    error(response, 409, "MODELS_ALREADY_INSTALLED")


async def test_a_fixture_is_accepted_on_the_development_profile_only(
    api: Api, downloaded: Path
) -> None:
    (downloaded / "fixture.json").write_text(json.dumps({"fixture": True}), encoding="utf-8")
    refused = await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})
    error(refused, 400, "MODEL_SOURCE_INVALID")  # a production build: not in the table

    api.backend.processing = _processing(api, LibraryProfile.DEVELOPMENT)
    accepted = await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})
    assert accepted.status_code == 201, accepted.text


async def test_an_install_prepares_the_processing_configuration_again(
    api: Api, downloaded: Path, trusted: None
) -> None:
    prepared: list[str] = []

    def prepare(_library: Any) -> dict[str, str]:
        prepared.append("prepared")
        return {"runtime_package": "READY"}

    api.backend.processing = dataclasses.replace(
        _processing(api, LibraryProfile.REAL), prepare=prepare
    )
    await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})

    assert prepared == ["prepared"]
    assert api.backend.capabilities["runtime_package"] == "READY"


async def test_a_package_the_store_cannot_install_is_a_refused_source(
    api: Api, downloaded: Path, trusted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise InvalidPackageError("the package does not match its manifest")

    monkeypatch.setattr("backend.api.routes.runtime_models.install_models", refuse)

    response = await api.client.post(f"{MODELS}/install", json={"path": str(downloaded)})

    refused = error(response, 400, "MODEL_SOURCE_INVALID")
    assert "manifest" not in refused["message"]  # the store's own words stay in the logs


def _processing(api: Api, profile: LibraryProfile) -> Any:
    return ProcessingSettings(
        client_for=lambda _plan: None,
        request_for=lambda _session: {},
        max_pixels=1000,
        recognition_k=5,
        lease_for=timedelta(minutes=1),
        idle_seconds=1.0,
        owner="test",
        profile=profile,
    )


async def test_readiness_follows_what_is_true_now_not_what_was_true_at_the_start(
    api: Api,
) -> None:
    async def state() -> str:
        return str((await api.client.get("/readiness")).json()["state"])

    api.backend.capabilities["runtime_package"] = "UNAVAILABLE"  # a first run: no models yet
    assert await state() == "DEGRADED"
    api.backend.capabilities["runtime_package"] = "READY"  # the user installed them
    assert await state() == "READY"
    api.backend.capabilities["recovery"] = "DEGRADED"  # work owed later (a deletion to finish)
    assert await state() == "DEGRADED"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("NOT_STARTED", "READY"),  # the worker starts on first use
        ("READY", "READY"),
        ("UNAVAILABLE", "DEGRADED"),
        ("DEGRADED", "DEGRADED"),
        ("FAILED", "DEGRADED"),  # a worker that keeps crashing
        ("STOPPED", "DEGRADED"),
    ],
)
async def test_readiness_follows_the_capabilities_the_processing_reports_live(
    api: Api, value: str, expected: str
) -> None:
    live = {"ml_worker": "READY"}
    api.backend.processing = dataclasses.replace(
        _processing(api, LibraryProfile.REAL), capabilities=lambda: live
    )
    assert (await api.client.get("/readiness")).json()["state"] == "READY"

    live["ml_worker"] = value
    body = (await api.client.get("/readiness")).json()

    assert (body["state"], body["capabilities"]["ml_worker"]) == (expected, value)
