"""Explicit FFmpeg retry is authenticated and clears the persisted repair budget."""

import sys
from pathlib import Path

import pytest

from backend.api.routes import runtime_ffmpeg
from backend.infrastructure.media import ffmpeg_install
from backend.infrastructure.media.ffmpeg_install import installation_lock
from backend.infrastructure.media.ffmpeg_recovery import claim_repair
from backend.infrastructure.media.video import MediaTools, MediaToolsMissingError
from tests.fixtures.api import Api, error


async def test_retry_clears_budget_and_attempts_verified_resolution(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert api.backend.library is not None
    root = api.backend.library.roots.local_state_root
    with installation_lock(root):
        assert claim_repair(root / "runtime") == 1
        assert claim_repair(root / "runtime") == 2
    seen: list[Path] = []

    def resolve(state: Path, _environ: object) -> MediaTools:
        seen.append(state)
        assert not (state / "runtime" / "ffmpeg-repair-attempts").exists()
        return MediaTools(state / "ffmpeg.exe", state / "ffprobe.exe")

    monkeypatch.setattr(runtime_ffmpeg, "media_tools", resolve)
    monkeypatch.setattr(runtime_ffmpeg, "check_tool_versions", lambda _tools: None)
    response = await api.client.post("/api/v1/runtime/ffmpeg/retry")
    assert response.status_code == 200
    assert response.json() == {"available": True}
    assert seen == [root]


async def test_retry_reports_unavailable_without_private_paths(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(_state: Path, _environ: object) -> MediaTools:
        raise MediaToolsMissingError("private path")

    monkeypatch.setattr(runtime_ffmpeg, "media_tools", unavailable)
    response = await api.client.post("/api/v1/runtime/ffmpeg/retry")
    body = error(response, 503, "MEDIA_TOOLS_UNAVAILABLE")
    assert "private path" not in str(body)


async def test_retry_requires_authentication(api: Api) -> None:
    response = await api.client.post(
        "/api/v1/runtime/ffmpeg/retry", headers={"Authorization": "Bearer wrong"}
    )
    assert response.status_code == 401


@pytest.mark.skipif(sys.platform != "win32", reason="automatic install is Windows-only")
async def test_explicit_retry_starts_new_bounded_episode(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert api.backend.library is not None
    root = api.backend.library.roots.local_state_root
    with installation_lock(root):
        assert claim_repair(root / "runtime") == 1
        assert claim_repair(root / "runtime") == 2

    def unavailable(_destination: Path) -> None:
        raise OSError("fixture network failure")

    monkeypatch.setattr(ffmpeg_install, "_download_archive", unavailable)
    response = await api.client.post("/api/v1/runtime/ffmpeg/retry")
    error(response, 503, "MEDIA_TOOLS_UNAVAILABLE")
    assert (root / "runtime" / "ffmpeg-repair-attempts").read_text() == "1"
