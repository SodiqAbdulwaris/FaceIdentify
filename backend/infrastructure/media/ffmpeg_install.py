"""Download and publish the pinned FFmpeg runtime when no local tools are available."""

import hashlib
import shutil
import tempfile
import threading
import time
import urllib.request
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from backend.infrastructure.media.ffmpeg_pins import verify_pinned_files
from backend.infrastructure.storage.library_lock import LibraryLock, LibraryLockedError

URL = (
    "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-10-31-12-59/"
    "ffmpeg-n9.0.2-39-g7adfbe40dc-win64-lgpl-shared-9.0.zip"
)
SHA256 = "e907b01fa4783913151237e37df2a10fa97d99a1598a021bf59d4ae62ffed4c0"
MANIFEST = "SHA256SUMS"
KEEP = ("ffmpeg.exe", "ffprobe.exe", "LICENSE.txt")
_lock = threading.Lock()
MAX_DOWNLOAD = 100 * 1024 * 1024
MAX_DOWNLOAD_SECONDS = 300
ALLOWED_DOWNLOAD_HOSTS = {"github.com", "release-assets.githubusercontent.com"}


def _approved_download_url(url: str) -> bool:
    try:
        target = urlsplit(url)
        return (
            target.scheme.lower() == "https"
            and target.hostname in ALLOWED_DOWNLOAD_HOSTS
            and target.port in (None, 443)
            and target.username is None
            and target.password is None
        )
    except ValueError:
        return False


class HttpsRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Any:
        if not _approved_download_url(newurl):
            raise ValueError("FFmpeg download redirected to an unapproved URL")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@contextmanager
def installation_lock(state: Path) -> Iterator[None]:
    """Refuse a concurrent installer, including one in a different process."""
    state.mkdir(parents=True, exist_ok=True)
    try:
        with LibraryLock(state / ".ffmpeg-install-lock"):
            yield
    except LibraryLockedError as error:
        raise OSError("Another FFmpeg installation is in progress") from error


def install_archive(archive_path: Path, state: Path, *, replace: bool = False) -> Path:
    with installation_lock(state):
        return _install_archive(archive_path, state, replace=replace)


def _install_archive(archive_path: Path, state: Path, *, replace: bool = False) -> Path:
    if hashlib.sha256(archive_path.read_bytes()).hexdigest() != SHA256:
        raise ValueError("FFmpeg archive checksum does not match the pinned build")
    runtime = state / "runtime"
    target = runtime / "ffmpeg"
    backup = runtime / "ffmpeg.previous"
    runtime.mkdir(parents=True, exist_ok=True)
    if backup.exists() and not target.exists():
        backup.rename(target)
    if target.exists() and not replace:
        raise FileExistsError(f"FFmpeg is already installed in {target}")
    with tempfile.TemporaryDirectory(prefix="ffmpeg.", dir=runtime) as temp:
        staging = Path(temp) / "files"
        staging.mkdir()
        with zipfile.ZipFile(archive_path) as archive:
            for member in archive.infolist():
                name = PurePosixPath(member.filename).name
                if not member.is_dir() and (name in KEEP or name.endswith(".dll")):
                    if (staging / name).exists():
                        raise ValueError(f"duplicate FFmpeg archive member: {name}")
                    (staging / name).write_bytes(archive.read(member))
        if any(not (staging / name).is_file() for name in KEEP):
            raise ValueError("FFmpeg archive is missing required files")
        verify_pinned_files(staging)
        sums = "".join(
            f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n"
            for file in sorted(staging.iterdir())
        )
        (staging / MANIFEST).write_text(sums, encoding="utf-8")
        if backup.exists():
            shutil.rmtree(backup)
        if target.exists():
            target.rename(backup)
        staging.rename(target)
        if backup.exists():
            shutil.rmtree(backup)
    return target


def download_and_install(state: Path, *, replace: bool = False) -> Path:
    with _lock:
        with installation_lock(state):
            return _download_and_install_locked(state, replace=replace)


def _download_and_install_locked(state: Path, *, replace: bool = False) -> Path:
    """Caller holds installation_lock while checking and installing the runtime."""
    target = state / "runtime" / "ffmpeg"
    if target.exists() and not replace:
        return target
    with tempfile.TemporaryDirectory(prefix="faceidentify-ffmpeg-") as temp:
        archive = Path(temp) / "ffmpeg.zip"
        request = urllib.request.Request(URL, headers={"User-Agent": "FaceIdentify"})
        started = time.monotonic()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), HttpsRedirect())
        with opener.open(request, timeout=30) as response, archive.open("wb") as out:
            if not _approved_download_url(response.geturl()):
                raise ValueError("FFmpeg download redirected to an unapproved URL")
            size = 0
            while chunk := response.read1(64 * 1024):
                if time.monotonic() - started > MAX_DOWNLOAD_SECONDS:
                    raise TimeoutError("FFmpeg download took too long")
                size += len(chunk)
                if size > MAX_DOWNLOAD:
                    raise ValueError("FFmpeg download exceeds the size limit")
                out.write(chunk)
        return _install_archive(archive, state, replace=replace)
