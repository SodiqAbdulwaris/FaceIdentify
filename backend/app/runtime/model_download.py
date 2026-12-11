"""Download the explicitly chosen reference archive and verify it before installation."""

import hashlib
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from backend.app.runtime.model_install import install_models
from backend.app.runtime.package_store import InstalledPackage, RuntimePackageStore

URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
SIZE = 288_621_354
SHA256 = "80ffe37d8a5940d59a7384c201a2a38d4741f2f3c51eef46ebb28218a7b0ca2f"
MAX_SECONDS = 1800
ALLOWED_HOSTS = {"github.com", "release-assets.githubusercontent.com"}
_download_lock = threading.Lock()


class ModelDownloadError(Exception):
    """A download failed without publishing an unverified model package."""


class HttpsRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Any:
        try:
            target = urlsplit(newurl)
            port = target.port
        except ValueError as error:
            raise ModelDownloadError(
                "The model source redirected to an unapproved address."
            ) from error
        if (
            target.scheme.lower() != "https"
            or target.hostname not in ALLOWED_HOSTS
            or target.username is not None
            or port not in (None, 443)
        ):
            raise ModelDownloadError("The model source redirected to an unapproved address.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_models(store: RuntimePackageStore) -> InstalledPackage:
    """Download only the pinned archive; install_models also checks each extracted model."""
    if not _download_lock.acquire(blocking=False):
        raise ModelDownloadError("A model download is already in progress.")
    try:
        return _download_models(store)
    finally:
        _download_lock.release()


def _download_models(store: RuntimePackageStore) -> InstalledPackage:
    temp_root = store.root.parent.parent / "temp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp_root) as scratch:
        archive = Path(scratch) / "models.zip"
        digest = hashlib.sha256()
        count = 0
        started = time.monotonic()
        request = urllib.request.Request(URL, headers={"User-Agent": "FaceIdentify"})
        opener = urllib.request.build_opener(HttpsRedirect())
        try:
            with opener.open(request, timeout=30) as response, archive.open("wb") as output:
                while chunk := response.read(64 * 1024):
                    count += len(chunk)
                    if count > SIZE or time.monotonic() - started > MAX_SECONDS:
                        raise ModelDownloadError("The model download exceeded its limit.")
                    digest.update(chunk)
                    output.write(chunk)
        except OSError as error:
            raise ModelDownloadError("The model download could not be completed.") from error
        if count != SIZE or digest.hexdigest() != SHA256:
            raise ModelDownloadError("The downloaded model archive did not pass verification.")
        return install_models(archive, store, allow_fixture=False)
