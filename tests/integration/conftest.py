"""Fixtures shared by the integration tests."""

from pathlib import Path

import pytest

from backend.infrastructure.media import ffmpeg_install
from tests.fixtures.story import opened  # noqa: F401 - registers the fixture


@pytest.fixture(autouse=True)
def refuse_unexpected_ffmpeg_download(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(_destination: Path) -> None:
        raise AssertionError("integration tests must use an installed FFmpeg fixture")

    monkeypatch.setattr(ffmpeg_install, "_download_archive", unexpected)
