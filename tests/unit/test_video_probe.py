"""Reading a video's facts from ffprobe's JSON, and finding the tools (M6 step 3; TST-063)."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import backend.infrastructure.media.video as video
from backend.infrastructure.media import ffmpeg_generations, ffmpeg_pins
from backend.infrastructure.media.ffmpeg_install import installation_lock
from backend.infrastructure.media.ffmpeg_recovery import claim_repair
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


def test_success_resets_only_the_current_generation_budget(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    first = runtime / "first"
    first.mkdir(parents=True)
    old = ffmpeg_generations.publish_generation(runtime, first)
    second = runtime / "second"
    second.mkdir()
    current = ffmpeg_generations.publish_generation(runtime, second)
    with installation_lock(tmp_path):
        assert claim_repair(runtime) == 1
    video.record_successful_use(MediaTools(old / "ffmpeg", old / "ffprobe", tmp_path))
    assert (runtime / "ffmpeg-repair-attempts").read_text() == "1"
    video.record_successful_use(MediaTools(current / "ffmpeg", current / "ffprobe", tmp_path))
    assert not (runtime / "ffmpeg-repair-attempts").exists()


def test_successful_probe_resets_repair_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    stage = runtime / "stage"
    stage.mkdir(parents=True)
    current = ffmpeg_generations.publish_generation(runtime, stage)
    with installation_lock(tmp_path):
        assert claim_repair(runtime) == 1
    payload = json.dumps(probe()).encode()
    monkeypatch.setattr(
        subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args, 0, payload)
    )
    tools = MediaTools(current / "ffmpeg", current / "ffprobe", tmp_path)
    assert probe_video(tools, tmp_path / "clip.mp4").width == 160
    assert not (runtime / "ffmpeg-repair-attempts").exists()


def test_protected_probe_holds_runtime_during_process_creation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = False

    @contextmanager
    def hold(_directory: Path) -> Iterator[None]:
        nonlocal held
        held = True
        try:
            yield
        finally:
            held = False

    def run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        assert held
        return subprocess.CompletedProcess("ffprobe", 0, json.dumps(probe()).encode())

    monkeypatch.setattr(video, "hold_pinned_files", hold)
    monkeypatch.setattr(video, "execution_options", lambda _tools: {})
    monkeypatch.setattr(subprocess, "run", run)
    tools = MediaTools(tmp_path / "ffmpeg", tmp_path / "ffprobe", protected=True)
    assert probe_video(tools, tmp_path / "clip.mp4").width == 160
    assert not held


def test_protected_execution_uses_controlled_search_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = tmp_path / "System32"
    system.mkdir()
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    monkeypatch.setenv("PATH", "untrusted-path")
    monkeypatch.setenv("FFREPORT", "file=untrusted.log")
    monkeypatch.setattr(video, "local_target", lambda path: path)
    options = video.execution_options(
        MediaTools(tmp_path / "ffmpeg", tmp_path / "ffprobe", protected=True)
    )
    assert options["cwd"] == str(system)
    assert options["env"]["PATH"] == str(system)
    assert "FFREPORT" not in options["env"]


@pytest.mark.parametrize("system", ["missing", "nonlocal", "absent"])
def test_protected_execution_refuses_unavailable_system_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, system: str
) -> None:
    if system == "missing":
        monkeypatch.delenv("SystemRoot", raising=False)
    else:
        monkeypatch.setenv("SystemRoot", str(tmp_path))
        monkeypatch.setattr(
            video, "local_target", lambda path: None if system == "nonlocal" else path
        )
    tools = MediaTools(tmp_path / "ffmpeg", tmp_path / "ffprobe", protected=True)
    with pytest.raises(MediaToolsMissingError, match="system directory"):
        video.execution_options(tools)


def test_runtime_guard_refuses_quarantined_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    @contextmanager
    def unavailable(_directory: Path) -> Iterator[None]:
        if _directory.name:
            raise OSError("file unavailable")
        yield

    monkeypatch.setattr(video, "hold_pinned_files", unavailable)
    tools = MediaTools(tmp_path / "ffmpeg", tmp_path / "ffprobe", protected=True)
    with pytest.raises(MediaToolsMissingError, match="unavailable or invalid"):
        with video.runtime_guard(tools):
            pytest.fail("unavailable runtime must not be used")


def test_success_does_not_reset_budget_while_installer_lock_is_held(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    stage = runtime / "stage"
    stage.mkdir(parents=True)
    selected = ffmpeg_generations.publish_generation(runtime, stage)
    with installation_lock(tmp_path):
        assert claim_repair(runtime) == 1
        video.record_successful_use(MediaTools(selected / "ffmpeg", selected / "ffprobe", tmp_path))
        assert (runtime / "ffmpeg-repair-attempts").read_text() == "1"


def test_retry_checks_both_executables_and_only_clears_on_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    stage = runtime / "stage"
    stage.mkdir(parents=True)
    current = ffmpeg_generations.publish_generation(runtime, stage)
    with installation_lock(tmp_path):
        assert claim_repair(runtime) == 1
    calls: list[str] = []

    def run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(command[0])
        if len(calls) == 2:
            raise subprocess.CalledProcessError(1, command)
        return subprocess.CompletedProcess(command, 0, b"")

    monkeypatch.setattr(subprocess, "run", run)
    tools = MediaTools(current / "ffmpeg", current / "ffprobe", tmp_path)
    with pytest.raises(MediaToolsMissingError, match="cannot start"):
        video.check_tool_versions(tools)
    assert calls == [str(tools.ffmpeg), str(tools.ffprobe)]
    assert (runtime / "ffmpeg-repair-attempts").read_text() == "1"
    monkeypatch.setattr(
        subprocess, "run", lambda command, **_kwargs: subprocess.CompletedProcess(command, 0, b"")
    )
    video.check_tool_versions(tools)
    assert not (runtime / "ffmpeg-repair-attempts").exists()


@pytest.mark.skipif(os.name != "nt", reason="the pinned runtime is Windows-only")
def test_selected_generation_uses_pinned_contents_not_its_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    stage = runtime / "stage"
    stage.mkdir(parents=True)
    names = ("ffmpeg.exe", "ffprobe.exe", "avcodec.dll", "LICENSE.txt")
    for name in names:
        (stage / name).write_bytes(name.encode())
    monkeypatch.setattr(
        ffmpeg_pins, "FILES", {name: hashlib.sha256(name.encode()).hexdigest() for name in names}
    )
    generation = ffmpeg_generations.publish_generation(runtime, stage)
    assert media_tools(tmp_path, {}).ffmpeg.parent == generation

    (generation / "avcodec.dll").write_bytes(b"changed")
    (generation / MANIFEST).write_text("forged", encoding="ascii")
    with pytest.raises(MediaToolsMissingError):
        media_tools(tmp_path, {})


@pytest.mark.parametrize("directory", ["relative/tools", "../tools", "\\\\host\\share\\tools"])
def test_override_rejects_relative_and_unc_paths_before_access(directory: str) -> None:
    with pytest.raises(MediaToolsMissingError, match="overrides are not supported") as refused:
        media_tools(Path("unused"), {FFMPEG_DIR_ENV: directory})
    assert FFMPEG_DIR_ENV in refused.value.advice
    assert directory not in refused.value.advice


@pytest.fixture(autouse=True)
def no_download(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(_state: Path, *, replace: bool = False) -> Path:
        raise OSError("runtime unavailable")

    monkeypatch.setattr(video, "_download_and_install_locked", unavailable)
    suffix = ".exe" if os.name == "nt" else ""
    names = (f"ffmpeg{suffix}", f"ffprobe{suffix}", "avcodec.dll", "LICENSE.txt")
    monkeypatch.setattr(
        ffmpeg_pins, "FILES", {name: hashlib.sha256(name.encode()).hexdigest() for name in names}
    )


@pytest.mark.skipif(os.name != "nt", reason="Windows local path policy")
def test_unverified_state_root_is_refused_before_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(video, "local_target", lambda _path: None)

    def forbidden(_state: Path, *, replace: bool = False) -> Path:
        pytest.fail("an unverified state root must not be accessed")

    monkeypatch.setattr(video, "_download_and_install_locked", forbidden)
    with pytest.raises(MediaToolsMissingError, match="not a verified local path"):
        media_tools(tmp_path, {})
    with pytest.raises(MediaToolsMissingError, match="absolute local path"):
        media_tools(Path("relative-state"), {})


def test_invalid_generation_pointer_fails_closed_when_repair_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    pointer = runtime / "ffmpeg-current"
    pointer.write_text("../other", encoding="ascii")

    def fail(_state: Path, *, replace: bool = False) -> Path:
        assert replace
        raise OSError("download failed")

    monkeypatch.setattr(video, "_download_and_install_locked", fail)
    with pytest.raises(MediaToolsMissingError, match="Invalid FFmpeg generation pointer"):
        media_tools(tmp_path, {})
    assert pointer.read_text(encoding="ascii") == "../other"


def test_nonlocal_generation_pointer_is_not_repaired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def nonlocal_pointer(_runtime: Path) -> None:
        raise ValueError("FFmpeg generation pointer is not local")

    def forbidden(_state: Path, *, replace: bool = False) -> Path:
        pytest.fail("a nonlocal pointer must not trigger repair")

    monkeypatch.setattr(video, "selected_generation", nonlocal_pointer)
    monkeypatch.setattr(video, "_download_and_install_locked", forbidden)
    with pytest.raises(MediaToolsMissingError, match="Invalid FFmpeg generation pointer"):
        media_tools(tmp_path, {})


@pytest.mark.skipif(os.name != "nt", reason="automatic installation is Windows-only")
def test_invalid_generation_pointer_is_repaired_with_verified_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    pointer = runtime / "ffmpeg-current"
    pointer.write_bytes(b"\xff")

    def install(_state: Path, *, replace: bool = False) -> Path:
        assert replace
        assert pointer.read_bytes() == b"\xff"
        return ffmpeg_generations.publish_generation(
            runtime, installed_with_manifest(runtime / "stage")
        )

    monkeypatch.setattr(video, "_download_and_install_locked", install)
    assert media_tools(tmp_path, {}).ffmpeg.parent == ffmpeg_generations.selected_generation(
        runtime
    )


def test_system_tools_are_not_discovered_implicitly_and_missing_tools_can_be_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_discovery(_path: str) -> None:
        pytest.fail("system PATH must not be searched implicitly")

    monkeypatch.setattr(video, "_system_tools", refuse_discovery)

    def install(_state: Path, *, replace: bool = False) -> Path:
        staged = installed_with_manifest(tmp_path / "runtime" / "stage")
        return ffmpeg_generations.publish_generation(tmp_path / "runtime", staged)

    monkeypatch.setattr(video, "_download_and_install_locked", install)
    result = media_tools(tmp_path, {"PATH": "system"})
    assert result.ffmpeg.parent == ffmpeg_generations.selected_generation(tmp_path / "runtime")


@pytest.mark.parametrize("damage", ["extra", "binary", "hash"])
def test_unverified_bundled_tools_fall_back_to_verified_local_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    bundled = installed_with_manifest(tmp_path / "bundle")
    if damage == "extra":
        (bundled / "extra.dll").write_bytes(b"unexpected")
    elif damage == "binary":
        (bundled / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")).unlink()
    else:
        (bundled / "avcodec.dll").write_bytes(b"damaged")
    runtime = tmp_path / "state" / "runtime"
    local = ffmpeg_generations.publish_generation(
        runtime, installed_with_manifest(runtime / "stage")
    )
    monkeypatch.setattr(video, "_bundled_directory", lambda: bundled)
    assert media_tools(tmp_path / "state", {}).ffmpeg.parent == local


def test_verified_bundle_precedes_a_malformed_local_pointer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundled = installed_with_manifest(tmp_path / "bundle")
    runtime = tmp_path / "state" / "runtime"
    runtime.mkdir(parents=True)
    (runtime / "ffmpeg-current").write_text("invalid", encoding="ascii")
    monkeypatch.setattr(video, "_bundled_directory", lambda: bundled)
    assert media_tools(tmp_path / "state", {}).ffmpeg.parent == bundled


@pytest.mark.skipif(os.name != "nt", reason="automatic installation is Windows-only")
def test_legacy_backup_is_not_moved_or_trusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = tmp_path / "runtime" / "ffmpeg"
    backup = installed_with_manifest(local.with_name("ffmpeg.previous"))

    def no_network(_state: Path, *, replace: bool = False) -> Path:
        raise OSError("offline")

    monkeypatch.setattr(video, "_download_and_install_locked", no_network)
    with pytest.raises(MediaToolsMissingError, match="offline"):
        media_tools(tmp_path, {})
    assert backup.is_dir()
    assert not local.exists()


@pytest.mark.skipif(os.name != "nt", reason="automatic installation is Windows-only")
def test_incomplete_local_tools_are_replaced_by_a_verified_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    local = ffmpeg_generations.publish_generation(
        runtime, installed_with_manifest(runtime / "stage")
    )
    (local / "avcodec.dll").unlink()
    calls: list[bool] = []

    def repair(_state: Path, *, replace: bool = False) -> Path:
        calls.append(replace)
        return ffmpeg_generations.publish_generation(
            runtime, installed_with_manifest(runtime / "new")
        )

    monkeypatch.setattr(video, "_download_and_install_locked", repair)
    assert media_tools(tmp_path, {}).ffmpeg.parent != local
    assert calls == [True]


@pytest.mark.parametrize("missing", ["all", "ffmpeg", "ffprobe", "dll"])
def test_a_manifest_must_cover_executables_and_dlls(tmp_path: Path, missing: str) -> None:
    folder = installed_with_manifest(tmp_path / "tools")
    lines = (folder / MANIFEST).read_text(encoding="utf-8").splitlines()
    lines = [] if missing == "all" else [line for line in lines if missing not in line]
    (folder / MANIFEST).write_text("\n".join(lines), encoding="utf-8")
    with pytest.raises(MediaToolsMissingError, match="incomplete"):
        video._check_manifest(folder, required=True)


@pytest.mark.skipif(os.name != "nt", reason="automatic installation is Windows-only")
def test_concurrent_repairs_install_only_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    local = ffmpeg_generations.publish_generation(
        runtime, installed_with_manifest(runtime / "stage")
    )
    (local / "avcodec.dll").unlink()
    initial = threading.Barrier(2)
    counter_lock = threading.Lock()
    checks = 0
    installs = 0
    check = ffmpeg_pins.verify_pinned_files

    def synchronized_check(directory: Path) -> None:
        nonlocal checks
        with counter_lock:
            checks += 1
            first_checks = checks <= 2
        if first_checks:
            initial.wait(timeout=5)
        check(directory)

    def repair(_state: Path, *, replace: bool = False) -> Path:
        nonlocal installs
        installs += 1
        assert replace
        return ffmpeg_generations.publish_generation(
            runtime, installed_with_manifest(runtime / "new")
        )

    monkeypatch.setattr(video, "verify_pinned_files", synchronized_check)
    monkeypatch.setattr(video, "_download_and_install_locked", repair)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: media_tools(tmp_path, {}), range(2)))
    assert all(result.ffmpeg.parent != local for result in results)
    assert results[0].ffmpeg.parent == results[1].ffmpeg.parent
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
    names = (f"ffmpeg{suffix}", f"ffprobe{suffix}", "avcodec.dll", "LICENSE.txt")
    for name in names:
        (folder / name).write_bytes(name.encode())
    sums = "".join(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}\n" for name in names)
    (folder / MANIFEST).write_text(sums, encoding="utf-8")
    return folder


def test_tools_are_found_in_selected_generation_and_overrides_are_rejected(
    tmp_path: Path,
) -> None:
    runtime = tmp_path / "runtime"
    installed = ffmpeg_generations.publish_generation(
        runtime, installed_with_manifest(runtime / "stage")
    )
    elsewhere = tmp_path / "elsewhere"  # a developer's folder: no manifest needed
    suffix = ".exe" if os.name == "nt" else ""
    elsewhere.mkdir()
    (elsewhere / f"ffmpeg{suffix}").write_bytes(b"")
    (elsewhere / f"ffprobe{suffix}").write_bytes(b"")

    assert media_tools(tmp_path, {}).ffprobe == installed / f"ffprobe{suffix}"
    with pytest.raises(MediaToolsMissingError, match="overrides are not supported"):
        media_tools(tmp_path, {FFMPEG_DIR_ENV: str(elsewhere)})
    with pytest.raises(MediaToolsMissingError):
        media_tools(tmp_path / "nowhere", {})


def test_selected_tools_are_rechecked_after_the_first_use(
    tmp_path: Path,
) -> None:
    runtime = tmp_path / "runtime"
    folder = ffmpeg_generations.publish_generation(
        runtime, installed_with_manifest(runtime / "stage")
    )
    media_tools(tmp_path, {})

    (folder / "avcodec.dll").write_bytes(b"swapped after the check")
    with pytest.raises(MediaToolsMissingError):
        media_tools(tmp_path, {})


def test_pins_are_used_without_a_sibling_manifest(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    folder = ffmpeg_generations.publish_generation(
        runtime, installed_with_manifest(runtime / "stage")
    )
    (folder / MANIFEST).unlink()
    assert media_tools(tmp_path, {}).ffmpeg.parent == folder
    (folder / "avcodec.dll").write_bytes(b"modified")
    with pytest.raises(MediaToolsMissingError):
        media_tools(tmp_path, {})


def test_resolver_never_uses_legacy_manifest_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    folder = ffmpeg_generations.publish_generation(
        runtime, installed_with_manifest(runtime / "stage")
    )

    def forbidden(*_args: object, **_kwargs: object) -> None:
        pytest.fail("the resolver must trust independent pins, not a sibling manifest")

    monkeypatch.setattr(video, "_check_manifest", forbidden)
    assert media_tools(tmp_path, {}).ffmpeg.parent == folder


def test_a_changed_or_missing_file_is_refused_before_the_first_use(tmp_path: Path) -> None:
    changed = installed_with_manifest(tmp_path / "changed")
    (changed / "avcodec.dll").write_bytes(b"not what was installed")
    with pytest.raises(MediaToolsMissingError, match="avcodec.dll.*does not match"):
        video._check_manifest(changed, required=True)

    missing = installed_with_manifest(tmp_path / "missing")
    (missing / "avcodec.dll").unlink()
    with pytest.raises(MediaToolsMissingError, match="avcodec.dll"):
        video._check_manifest(missing, required=True)


def test_a_manifest_line_cannot_point_outside_its_folder(tmp_path: Path) -> None:
    folder = installed_with_manifest(tmp_path / "ffmpeg")
    (tmp_path / "outside.dll").write_bytes(b"x")
    line = f"{hashlib.sha256(b'x').hexdigest()}  ../outside.dll\n"
    with (folder / MANIFEST).open("a", encoding="utf-8") as manifest:
        manifest.write(line)
    with pytest.raises(MediaToolsMissingError, match="outside.dll"):
        video._check_manifest(folder, required=True)


def test_legacy_manifest_reader_handles_missing_and_cached_files(tmp_path: Path) -> None:
    folder = installed_with_manifest(tmp_path / "legacy")
    manifest = folder / MANIFEST
    manifest.unlink()
    video._check_manifest(folder, required=False)
    with pytest.raises(MediaToolsMissingError, match="has no"):
        video._check_manifest(folder, required=True)
    sums = "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in folder.iterdir()
    )
    manifest.write_text(sums, encoding="utf-8")
    video._check_manifest(folder, required=True)
    video._check_manifest(folder, required=True)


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


@pytest.mark.skipif(sys.platform != "win32", reason="automatic install is Windows-only")
def test_another_installer_at_work_is_told_apart_from_a_failure(tmp_path: Path) -> None:
    with installation_lock(tmp_path):
        with pytest.raises(video.MediaToolsBusyError) as busy:
            media_tools(tmp_path, {})
    assert "being installed" in busy.value.advice
