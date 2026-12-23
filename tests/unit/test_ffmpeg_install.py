"""The on-demand runtime is checked before it becomes available."""

import asyncio
import hashlib
import io
import stat
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path

import anyio
import httpx
import pytest

from backend.infrastructure.media import ffmpeg_generations, ffmpeg_install, ffmpeg_pins
from backend.infrastructure.media.ffmpeg_recovery import claim_repair


@pytest.fixture(autouse=True)
def not_stopping() -> Iterator[None]:
    """A host stopped by an earlier test in this process leaves the signal set."""
    ffmpeg_install.stopping.clear()
    yield
    ffmpeg_install.stopping.clear()


def test_download_checks_archive_and_publishes_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        for name in ("ffmpeg.exe", "ffprobe.exe", "LICENSE.txt", "avcodec.dll"):
            archive.writestr(f"package/bin/{name}", name)
    payload = content.getvalue()

    mock_download(monkeypatch, lambda request: httpx.Response(200, stream=BytesStream(payload)))
    monkeypatch.setattr(ffmpeg_install, "SHA256", hashlib.sha256(payload).hexdigest())
    monkeypatch.setattr(
        ffmpeg_pins,
        "FILES",
        {
            name: hashlib.sha256(name.encode()).hexdigest()
            for name in ("ffmpeg.exe", "ffprobe.exe", "LICENSE.txt", "avcodec.dll")
        },
    )
    target = ffmpeg_install.download_and_install(tmp_path)
    assert (target / "ffmpeg.exe").read_text() == "ffmpeg.exe"
    assert (target / "SHA256SUMS").is_file()
    assert ffmpeg_install.download_and_install(tmp_path) == target

    monkeypatch.setattr(ffmpeg_install, "SHA256", "0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        ffmpeg_install.download_and_install(tmp_path / "other")
    assert ffmpeg_generations.selected_generation(tmp_path / "other" / "runtime") is None


def archive_with(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, names: list[str]) -> Path:
    archive_path = tmp_path / "package.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        for name in names:
            archive.writestr(name, name)
    monkeypatch.setattr(
        ffmpeg_install, "SHA256", hashlib.sha256(archive_path.read_bytes()).hexdigest()
    )
    monkeypatch.setattr(
        ffmpeg_pins,
        "FILES",
        {
            Path(name).name: hashlib.sha256(name.encode()).hexdigest()
            for name in names
            if Path(name).name in ("ffmpeg.exe", "ffprobe.exe", "LICENSE.txt")
            or name.endswith(".dll")
        },
    )
    return archive_path


def test_install_replacement_retains_the_selected_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = archive_with(
        tmp_path,
        monkeypatch,
        [
            "bin/ffmpeg.exe",
            "bin/ffprobe.exe",
            "bin/LICENSE.txt",
            "bin/avcodec.dll",
            "ignored.txt",
            "dir/",
        ],
    )
    state = tmp_path / "state"
    target = ffmpeg_install.install_archive(archive, state)
    assert not (target / "ignored.txt").exists()
    with pytest.raises(FileExistsError):
        ffmpeg_install.install_archive(archive, state)
    replacement = ffmpeg_install.install_archive(archive, state, replace=True)
    assert replacement != target
    assert (target / "ffmpeg.exe").is_file()
    assert (replacement / "ffmpeg.exe").is_file()
    assert ffmpeg_generations.selected_generation(state / "runtime") == replacement


def test_replacement_recovers_corrupt_pointer_only_after_verified_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = archive_with(
        tmp_path, monkeypatch, ["bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/LICENSE.txt"]
    )
    state = tmp_path / "state"
    runtime = state / "runtime"
    runtime.mkdir(parents=True)
    pointer = runtime / "ffmpeg-current"
    pointer.write_bytes(b"\xff")
    expected = ffmpeg_install.SHA256
    monkeypatch.setattr(ffmpeg_install, "SHA256", "0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        ffmpeg_install.install_archive(archive, state, replace=True)
    assert pointer.read_bytes() == b"\xff"
    monkeypatch.setattr(ffmpeg_install, "SHA256", expected)
    installed = ffmpeg_install.install_archive(archive, state, replace=True)
    assert ffmpeg_generations.selected_generation(runtime) == installed


@pytest.mark.parametrize("failures", [1, 3])
def test_staging_verification_sharing_violations_are_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failures: int
) -> None:
    archive = archive_with(
        tmp_path, monkeypatch, ["bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/LICENSE.txt"]
    )
    verify = ffmpeg_pins.verify_pinned_files
    calls = 0

    class SharingViolation(OSError):
        winerror = 32

    def verify_with_contention(path: Path) -> None:
        nonlocal calls
        calls += 1
        if calls <= failures:
            raise SharingViolation("verification sharing violation")
        verify(path)

    monkeypatch.setattr(ffmpeg_install, "verify_pinned_files", verify_with_contention)
    monkeypatch.setattr(time, "sleep", lambda _delay: None)
    if failures == 1:
        assert ffmpeg_install.install_archive(archive, tmp_path / "state").is_dir()
        assert calls == 2
    else:
        with pytest.raises(OSError, match="verification sharing violation"):
            ffmpeg_install.install_archive(archive, tmp_path / "state")
        assert calls == 3


def test_duplicate_unselected_archive_paths_are_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = archive_with(tmp_path, monkeypatch, ["docs/readme.txt", "DOCS/README.TXT"])
    with pytest.raises(ValueError, match="duplicate FFmpeg archive member"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")


def test_manifest_preparation_sharing_violation_is_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = archive_with(
        tmp_path, monkeypatch, ["bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/LICENSE.txt"]
    )
    read_bytes = Path.read_bytes
    calls = 0

    class SharingViolation(OSError):
        winerror = 32

    def blocked_once(path: Path) -> bytes:
        nonlocal calls
        if path.name == "ffmpeg.exe":
            calls += 1
            if calls == 1:
                raise SharingViolation("manifest sharing violation")
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", blocked_once)
    monkeypatch.setattr(time, "sleep", lambda _delay: None)
    result = ffmpeg_install.install_archive(archive, tmp_path / "state")
    assert (result / "SHA256SUMS").is_file()
    assert calls == 2


@pytest.mark.parametrize(
    ("names", "message"),
    [
        (["a/ffmpeg.exe", "b/ffmpeg.exe"], "duplicate"),
        (["a/ffmpeg.exe", "a/ffprobe.exe"], "missing required"),
    ],
)
def test_invalid_archives_are_not_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, names: list[str], message: str
) -> None:
    archive = archive_with(tmp_path, monkeypatch, names)
    state = tmp_path / "state"
    with pytest.raises(ValueError, match=message):
        ffmpeg_install.install_archive(archive, state)
    assert ffmpeg_generations.selected_generation(state / "runtime") is None


@pytest.mark.parametrize("name", ["../ffmpeg.exe", "/bin/ffmpeg.exe", "C:/ffmpeg.exe"])
def test_unsafe_archive_paths_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    archive = archive_with(tmp_path, monkeypatch, [name])
    with pytest.raises(ValueError, match="unsafe FFmpeg archive path"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")
    assert ffmpeg_generations.selected_generation(tmp_path / "state" / "runtime") is None


def test_archive_backslash_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = tmp_path / "package.zip"
    entry = zipfile.ZipInfo("placeholder")
    entry.filename = "bin\\ffmpeg.exe"
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr(entry, b"fixture")
    monkeypatch.setattr(ffmpeg_install, "SHA256", hashlib.sha256(archive.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="unsafe FFmpeg archive path"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")


def test_archive_symlink_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = tmp_path / "package.zip"
    link = zipfile.ZipInfo("bin/ffmpeg.exe")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr(link, "other")
    monkeypatch.setattr(ffmpeg_install, "SHA256", hashlib.sha256(archive.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="member type"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")


def test_archive_extraction_size_is_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = archive_with(tmp_path, monkeypatch, ["bin/ffmpeg.exe", "bin/ffprobe.exe"])
    monkeypatch.setattr(ffmpeg_install, "MAX_EXTRACTED_TOTAL", 1)
    with pytest.raises(ValueError, match="extraction size limit"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")


def test_download_staging_uses_the_verified_state_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = archive_with(
        tmp_path, monkeypatch, ["bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/LICENSE.txt"]
    )
    payload = archive.read_bytes()
    state = tmp_path / "state"
    seen: list[Path] = []

    def download(destination: Path) -> None:
        seen.append(destination)
        destination.write_bytes(payload)

    monkeypatch.setattr(ffmpeg_install, "_download_archive", download)
    result = ffmpeg_install.download_and_install(state)
    assert result.is_dir()
    assert len(seen) == 1
    assert seen[0].parent.parent == state
    assert not seen[0].exists()


def test_repeated_automatic_download_failures_stop_after_two_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    def unavailable(_destination: Path) -> None:
        nonlocal calls
        calls += 1
        raise OSError("network unavailable")

    monkeypatch.setattr(ffmpeg_install, "_download_archive", unavailable)
    for _ in range(2):
        with pytest.raises(OSError, match="network unavailable"):
            ffmpeg_install.download_and_install(tmp_path)
    with pytest.raises(OSError, match="after two repairs"):
        ffmpeg_install.download_and_install(tmp_path)
    assert calls == 2


def test_manual_archive_size_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = archive_with(tmp_path, monkeypatch, ["bin/ffmpeg.exe"])
    monkeypatch.setattr(ffmpeg_install, "MAX_DOWNLOAD", 1)
    with pytest.raises(ValueError, match="archive exceeds the size limit"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")


@pytest.mark.parametrize("failures", [2, 3])
def test_staging_sharing_violations_are_retried_with_a_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failures: int
) -> None:
    archive = archive_with(
        tmp_path, monkeypatch, ["bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/LICENSE.txt"]
    )
    original = zipfile.ZipFile
    calls = 0
    pauses: list[float] = []

    class SharingViolation(OSError):
        winerror = 32

    def open_archive(path: Path) -> zipfile.ZipFile:
        nonlocal calls
        calls += 1
        if calls <= failures:
            raise SharingViolation("sharing violation")
        return original(path)

    monkeypatch.setattr(zipfile, "ZipFile", open_archive)
    monkeypatch.setattr(time, "sleep", pauses.append)
    if failures == 2:
        result = ffmpeg_install.install_archive(archive, tmp_path / "state")
        assert (result / "ffmpeg.exe").is_file()
    else:
        with pytest.raises(OSError, match="sharing violation"):
            ffmpeg_install.install_archive(archive, tmp_path / "state")
        assert ffmpeg_generations.selected_generation(tmp_path / "state" / "runtime") is None
    assert calls == 3
    assert pauses == [0.2, 0.4]


@pytest.mark.parametrize("location", ["staging", "publication"])
def test_other_failures_are_not_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, location: str
) -> None:
    archive = archive_with(
        tmp_path, monkeypatch, ["bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/LICENSE.txt"]
    )
    pauses: list[float] = []

    class FixtureError(OSError):
        winerror = 32 if location == "publication" else 5

    def fail(*args: object) -> None:
        raise FixtureError("fixture failure")

    monkeypatch.setattr(time, "sleep", pauses.append)
    target = "_extract_archive" if location == "staging" else "publish_generation"
    monkeypatch.setattr(ffmpeg_install, target, fail)
    with pytest.raises(OSError, match="fixture failure"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")
    assert pauses == []


def test_unexpected_executable_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = archive_with(tmp_path, monkeypatch, ["bin/extra.exe"])
    with pytest.raises(ValueError, match="unexpected FFmpeg executable"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")


def test_archive_member_size_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = archive_with(tmp_path, monkeypatch, ["bin/ffmpeg.exe"])
    monkeypatch.setattr(ffmpeg_install, "MAX_EXTRACTED_FILE", 1)
    with pytest.raises(ValueError, match="member exceeds size limit"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")


class BytesStream(httpx.AsyncByteStream):
    def __init__(self, data: bytes) -> None:
        self.data = data

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.data


def mock_download(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> None:
    client = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: client(transport=transport, **kwargs)
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/file",
        "https://example.test/file",
        "https://github.com:444/file",
        "https://user@github.com/file",
    ],
)
def test_rejects_redirect_before_contacting_unapproved_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    contacted: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        contacted.append(request.url.host)
        return httpx.Response(302, headers={"location": url})

    mock_download(monkeypatch, respond)
    with pytest.raises(ValueError, match="unapproved"):
        ffmpeg_install._download_archive(tmp_path / "archive")
    assert contacted == ["github.com"]


def test_download_follows_approved_redirect_and_limits_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "github.com":
            return httpx.Response(
                302, headers={"location": "https://release-assets.githubusercontent.com/file"}
            )
        return httpx.Response(200, stream=BytesStream(b"payload"))

    mock_download(monkeypatch, respond)
    archive = tmp_path / "archive"
    ffmpeg_install._download_archive(archive)
    assert archive.read_bytes() == b"payload"
    monkeypatch.setattr(ffmpeg_install, "MAX_DOWNLOAD", 1)
    with pytest.raises(ValueError, match="size limit"):
        ffmpeg_install._download_archive(archive)


def test_a_failure_after_the_stop_was_reported_is_not_reported_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = anyio.run
    unhandled: list[object] = []
    monkeypatch.setattr(threading, "excepthook", unhandled.append)

    def run_then_fail(function: Callable[[], Awaitable[None]]) -> None:
        run(function)
        raise RuntimeError("the event loop did not close")

    monkeypatch.setattr(anyio, "run", run_then_fail)
    ffmpeg_install.stopping.set()
    with pytest.raises(ffmpeg_install.DownloadStoppedError):
        ffmpeg_install._download_archive(tmp_path / "archive")
    for thread in threading.enumerate():
        if thread.name == "ffmpeg-download":
            thread.join(10)
    assert unhandled == []


def test_download_cancels_stalled_response(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class SlowStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            await anyio.sleep_forever()
            yield b"unreachable"

    mock_download(monkeypatch, lambda request: httpx.Response(200, stream=SlowStream()))
    monkeypatch.setattr(ffmpeg_install, "MAX_DOWNLOAD_SECONDS", 0.01)
    with pytest.raises(TimeoutError):
        ffmpeg_install._download_archive(tmp_path / "archive")


def test_malformed_redirect_fails_without_following(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock_download(
        monkeypatch,
        lambda request: httpx.Response(302, headers={"location": "https://github.com:bad/file"}),
    )
    with pytest.raises(OSError, match="download failed"):
        ffmpeg_install._download_archive(tmp_path / "archive")
    assert not ffmpeg_install._approved_download_url("https://github.com:bad/file")


@pytest.mark.parametrize("status", [404, 500])
def test_http_error_fails_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    mock_download(monkeypatch, lambda request: httpx.Response(status))
    with pytest.raises(OSError, match="download failed"):
        ffmpeg_install._download_archive(tmp_path / "archive")


def test_redirect_limit_stops_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_download(monkeypatch, lambda request: httpx.Response(302, headers={"location": "/again"}))
    with pytest.raises(ValueError, match="too many"):
        ffmpeg_install._download_archive(tmp_path / "archive")


@pytest.mark.asyncio
async def test_download_can_be_called_from_running_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock_download(monkeypatch, lambda request: httpx.Response(200, stream=BytesStream(b"data")))
    archive = tmp_path / "archive"
    ffmpeg_install._download_archive(archive)
    assert archive.read_bytes() == b"data"


def test_other_process_cannot_replace_runtime_during_install(tmp_path: Path) -> None:
    program = "\n".join(
        [
            "import sys",
            "from pathlib import Path",
            "from backend.infrastructure.media.ffmpeg_install import install_archive",
            "try:",
            "    install_archive(Path('not-an-archive.zip'), Path(sys.argv[1]), replace=True)",
            "except OSError as error:",
            "    sys.exit(0 if 'in progress' in str(error) else 3)",
            "sys.exit(4)",
        ]
    )
    with ffmpeg_install.installation_lock(tmp_path):
        result = subprocess.run(
            [sys.executable, "-c", program, str(tmp_path)], capture_output=True, timeout=30,
            check=False,
        )  # fmt: skip
    assert result.returncode == 0, result.stderr.decode(errors="replace")


def test_second_installer_reports_the_existing_lock(tmp_path: Path) -> None:
    with ffmpeg_install.installation_lock(tmp_path):
        with pytest.raises(OSError, match="Another FFmpeg installation is in progress"):
            with ffmpeg_install.installation_lock(tmp_path):
                pytest.fail("the second installer must not hold the lock")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows local path policy")
def test_installer_rejects_nonlocal_state_before_creating_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "state"
    monkeypatch.setattr(ffmpeg_install, "local_target", lambda _path: None)
    with pytest.raises(OSError, match="absolute local path"):
        with ffmpeg_install.installation_lock(root):
            pytest.fail("an unverified root must not be accessed")
    assert not root.exists()
    with pytest.raises(OSError, match="absolute local path"):
        with ffmpeg_install.installation_lock(Path("relative-state")):
            pytest.fail("a relative root must not be accessed")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows local path policy")
def test_installer_rejects_nonlocal_runtime_child_before_locking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "state"
    monkeypatch.setattr(
        ffmpeg_install, "local_target", lambda path: None if path.name == "runtime" else path
    )
    with pytest.raises(OSError, match="absolute local path"):
        with ffmpeg_install.installation_lock(root):
            pytest.fail("an unverified runtime must not be accessed")
    assert not root.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows local path policy")
def test_installer_rejects_nonlocal_archive_before_opening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "package.zip"
    archive.write_bytes(b"fixture")
    monkeypatch.setattr(
        ffmpeg_install, "local_target", lambda path: None if path == archive else path
    )
    with pytest.raises(OSError, match="archive must be a local path"):
        ffmpeg_install.install_archive(archive, tmp_path / "state")


def test_non_windows_installer_does_not_use_windows_path_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = archive_with(
        tmp_path, monkeypatch, ["bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/LICENSE.txt"]
    )
    monkeypatch.setattr(sys, "platform", "fixture-platform")

    def forbidden(_path: Path) -> None:
        pytest.fail("Windows local path checks must not run on another platform")

    monkeypatch.setattr(ffmpeg_install, "local_target", forbidden)
    installed = ffmpeg_install.install_archive(archive, tmp_path / "state")
    assert (installed / "ffmpeg.exe").is_file()


@pytest.mark.parametrize("earlier_failures", [0, 1])
def test_a_download_stopped_by_shutdown_ends_at_once_and_is_not_a_failed_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, earlier_failures: int
) -> None:
    lookup = threading.Event()

    async def stalled(_archive: Path) -> None:
        ffmpeg_install.stopping.set()  # the app closes during a DNS lookup, which cannot be stopped
        await asyncio.get_running_loop().run_in_executor(None, lookup.wait, 15)

    monkeypatch.setattr(ffmpeg_install, "_fetch_archive", stalled)
    with ffmpeg_install.installation_lock(tmp_path):
        for _ in range(earlier_failures):
            claim_repair(tmp_path / "runtime")
    started = time.monotonic()
    try:
        for _ in range(3):  # more often than the two automatic attempts allow
            with pytest.raises(ffmpeg_install.DownloadStoppedError):
                ffmpeg_install.download_and_install(tmp_path)
            assert time.monotonic() - started < 10
    finally:
        lookup.set()
    budget = tmp_path / "runtime" / "ffmpeg-repair-attempts"
    assert (budget.read_text() if budget.exists() else "0") == str(earlier_failures)
    assert not list(tmp_path.glob("faceidentify-ffmpeg-*"))
