"""Download and publish the pinned FFmpeg runtime when no local tools are available."""

import asyncio
import hashlib
import stat
import sys
import tempfile
import threading
import time
import zipfile
from collections.abc import Iterator
from concurrent.futures import Future
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from urllib.parse import urljoin, urlsplit

import anyio
import httpx

from backend.infrastructure.media import ffmpeg_pins
from backend.infrastructure.media.ffmpeg_generations import (
    publish_generation,
    selected_for_replacement,
    selected_generation,
)
from backend.infrastructure.media.ffmpeg_pins import verify_pinned_files
from backend.infrastructure.media.ffmpeg_recovery import claim_repair, return_repair
from backend.infrastructure.storage.library_lock import LibraryLock, LibraryLockedError
from backend.infrastructure.storage.local_path import local_target

URL = (
    "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-10-31-12-59/"
    "ffmpeg-n9.0.2-39-g7adfbe40dc-win64-lgpl-shared-9.0.zip"
)
SHA256 = "e907b01fa4783913151237e37df2a10fa97d99a1598a021bf59d4ae62ffed4c0"
MANIFEST = "SHA256SUMS"
KEEP = ("ffmpeg.exe", "ffprobe.exe", "LICENSE.txt")
_lock = threading.Lock()
MAX_DOWNLOAD = 100 * 1024 * 1024
MAX_DOWNLOAD_SECONDS = 3600
MAX_REDIRECTS = 5
MAX_EXTRACTED_FILE = 128 * 1024 * 1024
MAX_EXTRACTED_TOTAL = 224 * 1024 * 1024
ALLOWED_DOWNLOAD_HOSTS = {"github.com", "release-assets.githubusercontent.com"}


# Set while the backend shuts down: a download then ends at once, so the library is let go.
stopping = threading.Event()


class DownloadStoppedError(OSError):
    """The backend is shutting down, so the download was given up. Not a failed attempt."""


class InstallerBusyError(OSError):
    """Another installer holds the installation lock."""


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


async def _fetch_archive(archive: Path) -> None:
    url = URL
    with anyio.fail_after(MAX_DOWNLOAD_SECONDS):
        async with httpx.AsyncClient(
            follow_redirects=False,
            trust_env=False,
            timeout=30,
            headers={"User-Agent": "FaceIdentify", "Accept-Encoding": "identity"},
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                if not _approved_download_url(url):
                    raise ValueError("FFmpeg download redirected to an unapproved URL")
                async with client.stream("GET", url) as response:
                    if response.is_redirect:
                        location = response.headers["location"]
                        url = urljoin(url, location)
                        continue
                    response.raise_for_status()
                    size = 0
                    with archive.open("wb") as output:
                        async for chunk in response.aiter_raw(64 * 1024):
                            size += len(chunk)
                            if size > MAX_DOWNLOAD:
                                raise ValueError("FFmpeg download exceeds the size limit")
                            output.write(chunk)
                    return
            raise ValueError("FFmpeg download redirected too many times")


async def _fetch_unless_stopping(archive: Path) -> None:
    fetching = asyncio.create_task(_fetch_archive(archive))
    while not fetching.done():
        if stopping.is_set():
            fetching.cancel()
            await asyncio.wait({fetching})
            raise DownloadStoppedError("The FFmpeg download was stopped")
        await asyncio.wait({fetching}, timeout=0.1)
    fetching.result()


def _download_archive(archive: Path) -> None:
    # The resolver has synchronous callers, including code already on an event loop.
    outcome: Future[None] = Future()

    async def fetch() -> None:
        try:
            await _fetch_unless_stopping(archive)
        except DownloadStoppedError as error:
            # Told now: the event loop does not end until a DNS lookup in progress does.
            outcome.set_exception(error)

    def run() -> None:
        failure: BaseException | None = None
        try:
            anyio.run(fetch)
        except BaseException as error:
            failure = error
        if not outcome.done():  # (a stopped download has already said so)
            outcome.set_exception(failure)  # (None: it succeeded)

    threading.Thread(target=run, name="ffmpeg-download", daemon=True).start()
    try:
        outcome.result()
    except httpx.HTTPError as error:
        raise OSError("FFmpeg download failed") from error


@contextmanager
def installation_lock(state: Path) -> Iterator[None]:
    """Refuse a concurrent installer, including one in a different process."""
    if sys.platform == "win32":
        runtime = state / "runtime"
        paths = (
            state,
            runtime,
            runtime / "ffmpeg-generations",
            runtime / "ffmpeg-repair-attempts",
            state / ".ffmpeg-install-lock" / "database" / ".lock",
        )
        if not state.is_absolute() or any(local_target(path) is None for path in paths):
            raise OSError("FFmpeg state root must be an absolute local path")
    state.mkdir(parents=True, exist_ok=True)
    try:
        with LibraryLock(state / ".ffmpeg-install-lock"):
            yield
    except LibraryLockedError as error:
        raise InstallerBusyError("Another FFmpeg installation is in progress") from error


def install_archive(archive_path: Path, state: Path, *, replace: bool = False) -> Path:
    with installation_lock(state):
        return _install_archive(archive_path, state, replace=replace)


def _install_archive(archive_path: Path, state: Path, *, replace: bool = False) -> Path:
    for attempt in range(2):
        try:
            return _install_archive_once(archive_path, state, replace=replace)
        except _StagingSharingViolation:
            time.sleep(0.2 * (attempt + 1))
    try:
        return _install_archive_once(archive_path, state, replace=replace)
    except _StagingSharingViolation as error:
        raise error.original from None


class _StagingSharingViolation(Exception):
    def __init__(self, original: OSError) -> None:
        self.original = original


def _install_archive_once(archive_path: Path, state: Path, *, replace: bool = False) -> Path:
    if sys.platform == "win32":
        archive_path = archive_path.absolute()
        if local_target(archive_path) is None:
            raise OSError("FFmpeg archive must be a local path")
    digest = hashlib.sha256()
    archive_size = 0
    with archive_path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            archive_size += len(chunk)
            if archive_size > MAX_DOWNLOAD:
                raise ValueError("FFmpeg archive exceeds the size limit")
            digest.update(chunk)
    if digest.hexdigest() != SHA256:
        raise ValueError("FFmpeg archive checksum does not match the pinned build")
    runtime = state / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    selected = selected_for_replacement(runtime) if replace else selected_generation(runtime)
    if selected is not None and not replace:
        raise FileExistsError(f"FFmpeg is already installed in {selected}")
    with tempfile.TemporaryDirectory(prefix="ffmpeg.", dir=runtime) as temp:
        staging = Path(temp) / "files"
        staging.mkdir()
        try:
            _extract_archive(archive_path, staging)
            if any(not (staging / name).is_file() for name in KEEP):
                raise ValueError("FFmpeg archive is missing required files")
            verify_pinned_files(staging)
            sums = "".join(
                f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n"
                for file in sorted(staging.iterdir())
            )
            (staging / MANIFEST).write_text(sums, encoding="utf-8")
        except OSError as error:
            if getattr(error, "winerror", None) in (32, 33):
                raise _StagingSharingViolation(error) from error
            raise
        return publish_generation(runtime, staging)


def _extract_archive(archive_path: Path, staging: Path) -> None:
    with zipfile.ZipFile(archive_path) as archive:
        seen: set[str] = set()
        seen_paths: set[str] = set()
        extracted = 0
        for member in archive.infolist():
            path = PurePosixPath(member.filename)
            if (
                path.is_absolute()
                or "\\" in member.orig_filename
                or any(part in (".", "..") or ":" in part for part in path.parts)
            ):
                raise ValueError("unsafe FFmpeg archive path")
            normalized = str(path).casefold()
            if normalized in seen_paths:
                raise ValueError(f"duplicate FFmpeg archive member: {path}")
            seen_paths.add(normalized)
            kind = stat.S_IFMT(member.external_attr >> 16) if member.create_system == 3 else 0
            if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError("unsafe FFmpeg archive member type")
            name = path.name
            if not member.is_dir() and name.lower().endswith((".exe", ".dll")):
                if name not in ffmpeg_pins.FILES and name != "ffplay.exe":
                    raise ValueError("unexpected FFmpeg executable or DLL")
            if not member.is_dir() and name in ffmpeg_pins.FILES:
                if name.casefold() in seen:
                    raise ValueError(f"duplicate FFmpeg archive member: {name}")
                seen.add(name.casefold())
                if member.file_size > MAX_EXTRACTED_FILE:
                    raise ValueError("FFmpeg archive member exceeds size limit")
                with archive.open(member) as source, (staging / name).open("xb") as output:
                    member_size = 0
                    while chunk := source.read(64 * 1024):
                        member_size += len(chunk)
                        extracted += len(chunk)
                        if member_size > MAX_EXTRACTED_FILE or extracted > MAX_EXTRACTED_TOTAL:
                            raise ValueError("FFmpeg archive exceeds extraction size limit")
                        output.write(chunk)


def download_and_install(state: Path, *, replace: bool = False) -> Path:
    with _lock:
        with installation_lock(state):
            return _download_and_install_locked(state, replace=replace)


def _download_and_install_locked(state: Path, *, replace: bool = False) -> Path:
    """Caller holds installation_lock while checking and installing the runtime."""
    runtime = state / "runtime"
    target = selected_for_replacement(runtime) if replace else selected_generation(runtime)
    if target is not None and not replace:
        return target
    claimed = claim_repair(state / "runtime")
    with tempfile.TemporaryDirectory(prefix="faceidentify-ffmpeg-", dir=state) as temp:
        archive = Path(temp) / "ffmpeg.zip"
        try:
            _download_archive(archive)
        except DownloadStoppedError:
            return_repair(state / "runtime", claimed)
            raise
        return _install_archive(archive, state, replace=replace)
