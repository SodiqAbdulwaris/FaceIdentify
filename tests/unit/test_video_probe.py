"""Reading a video's facts from ffprobe's JSON, and finding the tools (M6 step 3; TST-063)."""

import hashlib
import os
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import backend.infrastructure.media.video as video
from backend.infrastructure.media.video import (
    FFMPEG_DIR_ENV,
    MANIFEST,
    CorruptVideoError,
    MediaTools,
    MediaToolsMissingError,
    UnsupportedVideoError,
    is_video_name,
    media_tools,
    probe_video,
    video_facts,
)

MP4 = "mov,mp4,m4a,3gp,3g2,mj2"


@pytest.mark.parametrize("directory", ["relative/tools", "../tools", "\\\\host\\share\\tools"])
def test_override_rejects_relative_and_unc_paths_before_access(directory: str) -> None:
    with pytest.raises(MediaToolsMissingError, match="absolute, non-UNC"):
        media_tools(Path("unused"), {FFMPEG_DIR_ENV: directory})


@pytest.fixture(autouse=True)
def no_download(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(_state: Path, *, replace: bool = False) -> Path:
        raise OSError("runtime unavailable")

    monkeypatch.setattr(video, "_download_and_install_locked", unavailable)


def test_system_tools_are_not_discovered_implicitly_and_missing_tools_can_be_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_discovery(_path: str) -> None:
        pytest.fail("system PATH must not be searched implicitly")

    monkeypatch.setattr(video, "_system_tools", refuse_discovery)
    installed = installed_with_manifest(tmp_path / "runtime" / "ffmpeg")
    monkeypatch.setattr(video, "_download_and_install_locked", lambda _state: installed)
    # Exercise the missing path before the simulated installer publishes its files.
    shutil.rmtree(installed)

    def install(_state: Path, *, replace: bool = False) -> Path:
        return installed_with_manifest(installed)

    monkeypatch.setattr(video, "_download_and_install_locked", install)
    assert media_tools(tmp_path, {"PATH": "system"}).ffmpeg.parent == installed


@pytest.mark.parametrize("damage", ["manifest", "binary", "hash"])
def test_unverified_bundled_tools_fall_back_to_verified_local_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    bundled = installed_with_manifest(tmp_path / "bundle")
    if damage == "manifest":
        (bundled / MANIFEST).unlink()
    elif damage == "binary":
        (bundled / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")).unlink()
    else:
        (bundled / "avcodec.dll").write_bytes(b"damaged")
    local = installed_with_manifest(tmp_path / "state" / "runtime" / "ffmpeg")
    monkeypatch.setattr(video, "_bundled_directory", lambda: bundled)
    assert media_tools(tmp_path / "state", {}).ffmpeg.parent == local


@pytest.mark.skipif(os.name != "nt", reason="automatic installation is Windows-only")
def test_interrupted_replacement_recovers_valid_backup_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = tmp_path / "runtime" / "ffmpeg"
    backup = installed_with_manifest(local.with_name("ffmpeg.previous"))

    def no_network(_state: Path, *, replace: bool = False) -> Path:
        pytest.fail("a valid backup must be recovered without downloading")

    monkeypatch.setattr(video, "_download_and_install_locked", no_network)
    assert media_tools(tmp_path, {}).ffmpeg.parent == local
    assert not backup.exists()


@pytest.mark.skipif(os.name != "nt", reason="automatic installation is Windows-only")
def test_incomplete_local_tools_are_replaced_by_a_verified_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = installed_with_manifest(tmp_path / "runtime" / "ffmpeg")
    (local / MANIFEST).unlink()
    calls: list[bool] = []

    def repair(_state: Path, *, replace: bool = False) -> Path:
        calls.append(replace)
        sums = "".join(
            f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n"
            for file in local.iterdir()
            if file.is_file()
        )
        (local / MANIFEST).write_text(sums, encoding="utf-8")
        return local

    monkeypatch.setattr(video, "_download_and_install_locked", repair)
    assert media_tools(tmp_path, {}).ffmpeg.parent == local
    assert calls == [True]


@pytest.mark.parametrize("missing", ["all", "ffmpeg", "ffprobe", "dll"])
def test_a_manifest_must_cover_executables_and_dlls(tmp_path: Path, missing: str) -> None:
    folder = installed_with_manifest(tmp_path / "tools")
    lines = (folder / MANIFEST).read_text(encoding="utf-8").splitlines()
    lines = [] if missing == "all" else [line for line in lines if missing not in line]
    (folder / MANIFEST).write_text("\n".join(lines), encoding="utf-8")
    with pytest.raises(MediaToolsMissingError, match="incomplete"):
        media_tools(tmp_path, {FFMPEG_DIR_ENV: str(folder)})


@pytest.mark.skipif(os.name != "nt", reason="automatic installation is Windows-only")
def test_concurrent_repairs_install_only_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = installed_with_manifest(tmp_path / "runtime" / "ffmpeg")
    (local / MANIFEST).unlink()
    initial = threading.Barrier(2)
    counter_lock = threading.Lock()
    checks = 0
    installs = 0
    check = video._check_manifest

    def synchronized_check(directory: Path, *, required: bool) -> None:
        nonlocal checks
        with counter_lock:
            checks += 1
            first_checks = checks <= 2
        if first_checks:
            initial.wait(timeout=5)
        check(directory, required=required)

    def repair(_state: Path, *, replace: bool = False) -> Path:
        nonlocal installs
        installs += 1
        assert replace
        sums = "".join(
            f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n"
            for file in local.iterdir()
            if file.is_file()
        )
        (local / MANIFEST).write_text(sums, encoding="utf-8")
        return local

    monkeypatch.setattr(video, "_check_manifest", synchronized_check)
    monkeypatch.setattr(video, "_download_and_install_locked", repair)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: media_tools(tmp_path, {}), range(2)))
    assert all(result.ffmpeg.parent == local for result in results)
    assert installs == 1


def test_system_tools_reject_unusable_executables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name, path: f"C:/tools/{name}.exe")

    def broken(*args: Any, **kwargs: Any) -> None:
        raise OSError("cannot start")

    monkeypatch.setattr(subprocess, "run", broken)
    assert video._system_tools("C:/tools") is None


def test_system_tools_require_a_matching_pair_and_directshow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(video, "os", SimpleNamespace(name="nt"))
    assert video._system_tools("") is None
    monkeypatch.setattr(shutil, "which", lambda name, path: f"C:/{name}/{name}.exe")
    assert video._system_tools("C:/tools") is None
    monkeypatch.setattr(shutil, "which", lambda name, path: f"C:/tools/{name}.exe")
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: SimpleNamespace(stdout=b"no device"))
    assert video._system_tools("C:/tools") is None
    available = b"\n".join(
        f" D {name}".encode()
        for name in (
            "fps",
            "scale",
            "ppm",
            "image2pipe",
            "avi",
            "matroska",
            "mov",
            "h264",
            "hevc",
            "mpeg4",
            "vp8",
            "vp9",
            "av1",
            "dshow",
        )
    )
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: SimpleNamespace(stdout=available))
    assert video._system_tools("C:/tools") is not None
    monkeypatch.setattr(video, "os", SimpleNamespace(name="posix"))
    assert video._system_tools("C:/tools") is not None


@pytest.mark.parametrize("missing", ["fps", "scale", "ppm", "image2pipe", "mov", "h264", "dshow"])
def test_system_tools_reject_missing_required_capabilities(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.setattr(video, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(shutil, "which", lambda name, path: f"C:/tools/{name}.exe")
    names = {
        "fps",
        "scale",
        "ppm",
        "image2pipe",
        "avi",
        "matroska",
        "mov",
        "h264",
        "hevc",
        "mpeg4",
        "vp8",
        "vp9",
        "av1",
        "dshow",
    } - {missing}
    output = b"\n".join(f" D {name}".encode() for name in sorted(names))
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: SimpleNamespace(stdout=output))
    assert video._system_tools("C:/tools") is None


def test_missing_tools_fail_without_automatic_install_outside_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(video, "os", SimpleNamespace(name="posix"))
    with pytest.raises(MediaToolsMissingError):
        media_tools(tmp_path, {})


def test_nonzero_ffprobe_exit_rejects_the_video(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: SimpleNamespace(returncode=1))
    with pytest.raises(CorruptVideoError):
        probe_video(MediaTools(tmp_path / "ffmpeg", tmp_path / "ffprobe"), tmp_path / "a.mp4")


def probe(stream: dict[str, Any] | None = None, **fmt: Any) -> dict[str, Any]:
    stream = {"codec_type": "video", "width": 160, "height": 120, **(stream or {})}
    return {"format": {"format_name": MP4, "duration": "2.0004", **fmt}, "streams": [stream]}


def test_the_facts_of_an_mp4() -> None:
    facts = video_facts(probe({"avg_frame_rate": "30000/1001"}), ".mp4")

    assert facts.mime_type == "video/mp4"
    assert (facts.width, facts.height, facts.rotation) == (160, 120, 0)
    assert facts.duration_ms == 2000  # rounded to the millisecond
    assert facts.frame_rate == Fraction(30000, 1001)


@pytest.mark.parametrize(
    ("family", "suffix", "mime"),
    [
        (MP4, ".mov", "video/quicktime"),
        (MP4, ".m4v", "video/mp4"),
        ("matroska,webm", ".webm", "video/webm"),
        ("matroska,webm", ".mkv", "video/x-matroska"),
        ("avi", ".avi", "video/x-msvideo"),
    ],
)
def test_the_mime_type_follows_the_container_and_the_name(
    family: str, suffix: str, mime: str
) -> None:
    assert video_facts(probe(format_name=family), suffix).mime_type == mime


@pytest.mark.parametrize(
    ("rotation", "shown"), [(90, (120, 160)), (-90, (120, 160)), (180, (160, 120))]
)
def test_a_rotation_of_a_quarter_turn_swaps_the_size_shown(
    rotation: int, shown: tuple[int, int]
) -> None:
    facts = video_facts(probe({"side_data_list": [{"other": 1}, {"rotation": rotation}]}), ".mp4")

    assert (facts.width, facts.height) == shown
    assert facts.rotation == rotation % 360


def test_the_stream_duration_is_used_when_the_container_has_none() -> None:
    assert video_facts(probe({"duration": "1.5"}, duration=None), ".mp4").duration_ms == 1500


@pytest.mark.parametrize(
    ("avg", "real", "expected"),
    [("0/0", "25/1", Fraction(25)), (None, None, None), ("0/0", "0/0", None), ("25/0", None, None)],
)
def test_a_missing_average_rate_falls_back_to_the_real_rate(
    avg: str | None, real: str | None, expected: Fraction | None
) -> None:
    facts = video_facts(probe({"avg_frame_rate": avg, "r_frame_rate": real}), ".mp4")

    assert facts.frame_rate == expected


def test_a_cover_picture_is_not_the_video_stream() -> None:
    data = probe({"disposition": {"attached_pic": 1}})

    with pytest.raises(UnsupportedVideoError):
        video_facts(data, ".mp4")


@pytest.mark.parametrize(
    "data",
    [
        {"format": {"format_name": "png_pipe"}, "streams": [{"codec_type": "video"}]},
        {"format": {"format_name": MP4}, "streams": [{"codec_type": "audio"}]},
        {},
    ],
)
def test_anything_but_a_video_in_a_supported_container_is_unsupported(
    data: dict[str, Any],
) -> None:
    with pytest.raises(UnsupportedVideoError):
        video_facts(data, ".mp4")


@pytest.mark.parametrize(
    "data", [probe({"width": 0}), probe({"height": 0}), probe(duration="0"), probe(duration=None)]
)
def test_a_video_without_a_size_or_a_duration_is_corrupt(data: dict[str, Any]) -> None:
    with pytest.raises(CorruptVideoError):
        video_facts(data, ".mp4")


def test_videos_are_recognised_by_their_name() -> None:
    assert is_video_name(Path("Film.MP4"))
    assert not is_video_name(Path("photo.png"))


def installed_with_manifest(folder: Path) -> Path:
    suffix = ".exe" if os.name == "nt" else ""
    folder.mkdir(parents=True)
    names = (f"ffmpeg{suffix}", f"ffprobe{suffix}", "avcodec.dll")
    for name in names:
        (folder / name).write_bytes(name.encode())
    sums = "".join(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}\n" for name in names)
    (folder / MANIFEST).write_text(sums, encoding="utf-8")
    return folder


def test_the_tools_are_found_in_the_local_state_or_where_the_environment_says(
    tmp_path: Path,
) -> None:
    installed = installed_with_manifest(tmp_path / "runtime" / "ffmpeg")
    elsewhere = tmp_path / "elsewhere"  # a developer's folder: no manifest needed
    suffix = ".exe" if os.name == "nt" else ""
    elsewhere.mkdir()
    (elsewhere / f"ffmpeg{suffix}").write_bytes(b"")
    (elsewhere / f"ffprobe{suffix}").write_bytes(b"")

    assert media_tools(tmp_path, {}).ffprobe == installed / f"ffprobe{suffix}"
    assert media_tools(tmp_path, {FFMPEG_DIR_ENV: str(elsewhere)}).ffmpeg.parent == elsewhere
    with pytest.raises(MediaToolsMissingError):
        media_tools(tmp_path / "nowhere", {})


def test_tools_that_match_their_manifest_are_accepted_once_and_trusted_after(
    tmp_path: Path,
) -> None:
    folder = installed_with_manifest(tmp_path / "ffmpeg")
    environment = {FFMPEG_DIR_ENV: str(folder)}
    media_tools(tmp_path, environment)

    (folder / "avcodec.dll").write_bytes(b"swapped after the check")
    media_tools(tmp_path, environment)  # the check happens before the first use, not on every call


def test_deleting_the_manifest_does_not_switch_the_check_off(tmp_path: Path) -> None:
    folder = installed_with_manifest(tmp_path / "runtime" / "ffmpeg")
    (folder / MANIFEST).unlink()

    with pytest.raises(MediaToolsMissingError, match=MANIFEST):
        media_tools(tmp_path, {})
    media_tools(
        tmp_path, {FFMPEG_DIR_ENV: str(folder)}
    )  # only a named development folder may go without


def test_a_changed_or_missing_file_is_refused_before_the_first_use(tmp_path: Path) -> None:
    changed = installed_with_manifest(tmp_path / "changed")
    (changed / "avcodec.dll").write_bytes(b"not what was installed")
    with pytest.raises(MediaToolsMissingError, match="avcodec.dll.*does not match"):
        media_tools(tmp_path, {FFMPEG_DIR_ENV: str(changed)})

    missing = installed_with_manifest(tmp_path / "missing")
    (missing / "avcodec.dll").unlink()
    with pytest.raises(MediaToolsMissingError, match="avcodec.dll"):
        media_tools(tmp_path, {FFMPEG_DIR_ENV: str(missing)})


def test_a_manifest_line_cannot_point_outside_its_folder(tmp_path: Path) -> None:
    folder = installed_with_manifest(tmp_path / "ffmpeg")
    (tmp_path / "outside.dll").write_bytes(b"x")
    line = f"{hashlib.sha256(b'x').hexdigest()}  ../outside.dll\n"
    with (folder / MANIFEST).open("a", encoding="utf-8") as manifest:
        manifest.write(line)
    with pytest.raises(MediaToolsMissingError, match="outside.dll"):
        media_tools(tmp_path, {FFMPEG_DIR_ENV: str(folder)})


def test_a_packaged_app_uses_the_ffmpeg_folder_its_installer_shipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shipped = installed_with_manifest(tmp_path / "app" / "ffmpeg")
    backend = tmp_path / "app" / "faceidentify-backend"
    backend.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(backend / "faceidentify-backend.exe"))

    assert media_tools(tmp_path / "state", {}).ffmpeg.parent == shipped.resolve()

    shutil.rmtree(shipped)  # no shipped folder: the machine-local state is looked at instead
    with pytest.raises(MediaToolsMissingError, match="runtime"):
        media_tools(tmp_path / "state", {})


def test_a_probe_that_takes_too_long_is_a_corrupt_video(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def slow(*args: Any, **kwargs: Any) -> None:
        raise subprocess.TimeoutExpired("ffprobe", kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", slow)

    with pytest.raises(CorruptVideoError, match="too long"):
        probe_video(MediaTools(tmp_path / "ffmpeg", tmp_path / "ffprobe"), tmp_path / "a.mp4")


def test_an_ffprobe_that_cannot_start_means_the_tools_are_missing(tmp_path: Path) -> None:
    tools = MediaTools(tmp_path / "ffmpeg.exe", tmp_path / "absent-ffprobe.exe")

    with pytest.raises(MediaToolsMissingError, match="cannot run"):
        probe_video(tools, tmp_path / "a.mp4")


@pytest.mark.parametrize(
    "output",
    [
        b"not json",
        b"[]",
        b'{"format": {"format_name": "avi"}, "streams": [{"codec_type": "video", "width": "x"}]}',
    ],
)
def test_output_that_cannot_be_read_is_a_corrupt_video(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, output: bytes
) -> None:
    monkeypatch.setattr(
        subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args, 0, output, b"")
    )

    with pytest.raises(CorruptVideoError, match="cannot be read"):
        probe_video(MediaTools(tmp_path / "ffmpeg", tmp_path / "ffprobe"), tmp_path / "a.avi")
