"""Bounded, user-requested download of the pinned reference model archive."""

import asyncio
import hashlib
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Literal
from urllib.parse import urljoin, urlsplit

import anyio
import httpx

from backend.app.runtime.model_install import install_models
from backend.app.runtime.package_store import InstalledPackage, RuntimePackageStore

URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
SIZE = 288_621_354
SHA256 = "80ffe37d8a5940d59a7384c201a2a38d4741f2f3c51eef46ebb28218a7b0ca2f"
MAX_SECONDS = 1800
MAX_REDIRECTS = 5
ALLOWED_HOSTS = {"github.com", "release-assets.githubusercontent.com"}


class ModelDownloadError(Exception):
    """A download failed without publishing an unverified model package."""


def _validate_url(url: str) -> str:
    try:
        target = urlsplit(url)
        port = target.port
    except ValueError as error:
        raise ModelDownloadError("The model source redirected to an unapproved address.") from error
    if (
        target.scheme.lower() != "https"
        or target.hostname not in ALLOWED_HOSTS
        or target.username is not None
        or port not in (None, 443)
    ):
        raise ModelDownloadError("The model source redirected to an unapproved address.")
    return url


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        follow_redirects=False,
        trust_env=False,
        timeout=30,
        headers={"User-Agent": "FaceIdentify", "Accept-Encoding": "identity"},
    )


async def _fetch(archive: Path, progress: Callable[[int], None]) -> None:
    digest = hashlib.sha256()
    count = 0
    url = URL
    try:
        with anyio.fail_after(MAX_SECONDS):
            async with _client() as client:
                for _ in range(MAX_REDIRECTS + 1):
                    async with client.stream("GET", _validate_url(url)) as response:
                        if response.is_redirect:
                            location = response.headers.get("location")
                            if not location:
                                raise ModelDownloadError(
                                    "The model source sent an invalid redirect."
                                )
                            url = urljoin(url, location)
                            continue
                        response.raise_for_status()
                        with archive.open("wb") as output:
                            async for chunk in response.aiter_raw(64 * 1024):
                                count += len(chunk)
                                if count > SIZE:
                                    raise ModelDownloadError(
                                        "The model download exceeded its size limit."
                                    )
                                digest.update(chunk)
                                output.write(chunk)
                                progress(count)
                        break
                else:
                    raise ModelDownloadError("The model source redirected too many times.")
    except (httpx.HTTPError, OSError, TimeoutError) as error:
        raise ModelDownloadError("The model download could not be completed.") from error
    if count != SIZE or digest.hexdigest() != SHA256:
        raise ModelDownloadError("The downloaded model archive did not pass verification.")


class ModelDownloads:
    """Own the operation independently of a client; drain installation before library close."""

    def __init__(self) -> None:
        self._task: asyncio.Task[InstalledPackage] | None = None
        self._installing = False
        self._stopping = False
        self.installation_lock = asyncio.Lock()
        self.phase: Literal[
            "idle", "downloading", "verifying_installing", "completed", "failed"
        ] = "idle"
        self.received_bytes = 0

    async def start(
        self, store: RuntimePackageStore, after_install: Callable[[], None]
    ) -> InstalledPackage:
        if self._stopping or (self._task is not None and not self._task.done()):
            raise ModelDownloadError("A model download is unavailable or already in progress.")
        self._installing = False
        self.phase = "downloading"
        self.received_bytes = 0
        task = asyncio.create_task(self._run(store, after_install))
        self._task = task
        task.add_done_callback(self._consume_result)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if self._stopping:
                raise ModelDownloadError("The model download was stopped.") from None
            raise

    def _consume_result(self, task: asyncio.Task[InstalledPackage]) -> None:
        if not task.cancelled():
            task.exception()
        if task is self._task and self.phase == "downloading":
            self.phase = "failed"

    async def _run(
        self, store: RuntimePackageStore, after_install: Callable[[], None]
    ) -> InstalledPackage:
        async with self.installation_lock:
            try:
                temp_root = store.root.parent.parent / "temp"
                temp_root.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(
                    prefix="model-download-", dir=temp_root
                ) as scratch:
                    archive = Path(scratch) / "models.zip"
                    await _fetch(archive, self._update_progress)
                    self._installing = True
                    self.phase = "verifying_installing"

                    def install() -> InstalledPackage:
                        result = install_models(archive, store, allow_fixture=False)
                        after_install()
                        return result

                    result = await asyncio.to_thread(install)
            except BaseException:
                self.phase = "failed"
                raise
            self.phase = "completed"
            return result

    def _update_progress(self, count: int) -> None:
        self.received_bytes = count

    def stop(self) -> None:
        self._stopping = True
        if self._task is not None and not self._task.done() and not self._installing:
            self._task.cancel()

    async def close(self) -> None:
        self.stop()
        if self._task is not None:
            await asyncio.gather(self._task, return_exceptions=True)
        async with self.installation_lock:
            pass
