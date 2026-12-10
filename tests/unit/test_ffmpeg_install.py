"""The on-demand runtime is checked before it becomes available."""

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.infrastructure.media import ffmpeg_install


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
            return "https://example.test/ffmpeg.zip"

    monkeypatch.setattr(urllib.request, "urlopen", lambda *_a, **_k: Response(payload))
    monkeypatch.setattr(ffmpeg_install, "SHA256", hashlib.sha256(payload).hexdigest())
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
