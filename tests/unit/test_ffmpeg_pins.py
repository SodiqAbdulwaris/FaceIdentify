"""Synthetic tests for independently pinned FFmpeg contents."""

import hashlib
import os
import sys
from pathlib import Path

import pytest

from backend.infrastructure.media import ffmpeg_pins


@pytest.mark.skipif(sys.platform != "win32", reason="Windows local path policy")
@pytest.mark.parametrize("nonlocal_name", ["directory", "ffmpeg.exe"])
def test_nonlocal_package_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nonlocal_name: str
) -> None:
    binary = tmp_path / "ffmpeg.exe"
    binary.write_bytes(b"fixture")
    monkeypatch.setattr(ffmpeg_pins, "FILES", {binary.name: hashlib.sha256(b"fixture").hexdigest()})
    monkeypatch.setattr(
        ffmpeg_pins,
        "local_target",
        lambda path: None if (path == tmp_path) == (nonlocal_name == "directory") else path,
    )
    with pytest.raises(ValueError, match="not local"):
        ffmpeg_pins.verify_pinned_files(tmp_path)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows local handle boundary")
def test_held_pinned_files_cannot_be_replaced_until_released(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "runtime"
    folder.mkdir()
    binary = folder / "ffmpeg.exe"
    binary.write_bytes(b"fixture")
    monkeypatch.setattr(ffmpeg_pins, "FILES", {binary.name: hashlib.sha256(b"fixture").hexdigest()})
    with ffmpeg_pins.hold_pinned_files(folder):
        with pytest.raises(PermissionError):
            binary.write_bytes(b"replacement")
        with pytest.raises(PermissionError):
            os.rename(folder, tmp_path / "replacement")
    binary.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="pinned contents"):
        with ffmpeg_pins.hold_pinned_files(folder):
            pytest.fail("changed contents must not be accepted")
    os.rename(folder, tmp_path / "replacement")


def test_pinned_contents_refuse_mutation_and_an_adjacent_forged_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = tmp_path / "ffmpeg.exe"
    tool.write_bytes(b"verified fixture")
    monkeypatch.setattr(
        ffmpeg_pins, "FILES", {tool.name: hashlib.sha256(b"verified fixture").hexdigest()}
    )
    ffmpeg_pins.verify_pinned_files(tmp_path)
    tool.write_bytes(b"modified fixture")
    (tmp_path / "SHA256SUMS").write_text(
        f"{hashlib.sha256(tool.read_bytes()).hexdigest()}  {tool.name}\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="pinned contents"):
        ffmpeg_pins.verify_pinned_files(tmp_path)


def test_pinned_contents_refuse_missing_and_extra_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ffmpeg_pins, "FILES", {"ffmpeg.exe": "0" * 64})
    with pytest.raises(ValueError, match="file set"):
        ffmpeg_pins.verify_pinned_files(tmp_path)
    (tmp_path / "ffmpeg.exe").write_bytes(b"fixture")
    (tmp_path / "unexpected.dll").write_bytes(b"fixture")
    with pytest.raises(ValueError, match="file set"):
        ffmpeg_pins.verify_pinned_files(tmp_path)


def test_pinned_contents_refuse_a_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "ffmpeg.exe").mkdir()
    monkeypatch.setattr(ffmpeg_pins, "FILES", {"ffmpeg.exe": "0" * 64})
    with pytest.raises(ValueError, match="non-regular"):
        ffmpeg_pins.verify_pinned_files(tmp_path)


def test_pinned_contents_refuse_a_link(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path.parent / (tmp_path.name + "-target")
    target.write_bytes(b"fixture")
    try:
        (tmp_path / "ffmpeg.exe").symlink_to(target)
    except OSError as error:
        pytest.skip(f"Creating a symlink is unavailable: {error}")
    monkeypatch.setattr(
        ffmpeg_pins, "FILES", {"ffmpeg.exe": hashlib.sha256(b"fixture").hexdigest()}
    )
    with pytest.raises(ValueError, match="non-regular"):
        ffmpeg_pins.verify_pinned_files(tmp_path)
