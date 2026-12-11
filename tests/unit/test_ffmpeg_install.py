"""The on-demand runtime is checked before it becomes available."""

import hashlib
import io
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.infrastructure.media import ffmpeg_install, ffmpeg_pins


def test_download_checks_archive_and_publishes_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        for name in ("ffmpeg.exe", "ffprobe.exe", "LICENSE.txt", "avcodec.dll"):
            archive.writestr(f"package/bin/{name}", name)
    payload = content.getvalue()

    class Response(io.BytesIO):
        def geturl(self) -> str:
            return "https://release-assets.githubusercontent.com/ffmpeg.zip"

    monkeypatch.setattr(
        urllib.request,
        "build_opener",
        lambda *_a: SimpleNamespace(open=lambda *_a, **_k: Response(payload)),
    )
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
    assert not (tmp_path / "other" / "runtime" / "ffmpeg").exists()

    moments = iter((0.0, 301.0))
    monkeypatch.setattr(ffmpeg_install, "time", SimpleNamespace(monotonic=lambda: next(moments)))
    with pytest.raises(TimeoutError, match="too long"):
        ffmpeg_install.download_and_install(tmp_path / "slow")
    assert not (tmp_path / "slow" / "runtime" / "ffmpeg").exists()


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


def test_install_recovers_backup_and_replaces_existing_runtime(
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
    backup = target.parent / "ffmpeg.previous"
    target.rename(backup)
    with pytest.raises(FileExistsError):
        ffmpeg_install.install_archive(archive, state)
    assert target.is_dir()
    backup.mkdir()
    (backup / "stale").write_text("stale")
    assert ffmpeg_install.install_archive(archive, state, replace=True) == target
    assert not backup.exists()
    assert (target / "ffmpeg.exe").is_file()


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
    assert not (state / "runtime" / "ffmpeg").exists()


def test_download_rejects_insecure_redirect_and_oversized_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Response(io.BytesIO):
        url = "http://example.test/ffmpeg.zip"

        def geturl(self) -> str:
            return self.url

    monkeypatch.setattr(
        urllib.request,
        "build_opener",
        lambda *_a: SimpleNamespace(open=lambda *_a, **_k: Response(b"payload")),
    )
    with pytest.raises(ValueError, match="unapproved"):
        ffmpeg_install.download_and_install(tmp_path / "redirect")
    monkeypatch.setattr(Response, "url", "https://release-assets.githubusercontent.com/ffmpeg.zip")
    monkeypatch.setattr(ffmpeg_install, "MAX_DOWNLOAD", 1)
    with pytest.raises(ValueError, match="size limit"):
        ffmpeg_install.download_and_install(tmp_path / "large")
    assert not (tmp_path / "large" / "runtime" / "ffmpeg").exists()


def test_redirect_handler_rejects_unapproved_urls_before_following() -> None:
    request = urllib.request.Request("https://example.test/start")
    handler = ffmpeg_install.HttpsRedirect()
    for url in (
        "http://github.com/file",
        "https://example.test/file",
        "https://github.com:444/file",
        "https://user@github.com/file",
    ):
        with pytest.raises(ValueError, match="unapproved"):
            handler.redirect_request(request, None, 302, "Found", {}, url)
    redirected = handler.redirect_request(
        request, None, 302, "Found", {}, "https://release-assets.githubusercontent.com/file"
    )
    assert redirected is not None
    assert redirected.full_url == "https://release-assets.githubusercontent.com/file"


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
