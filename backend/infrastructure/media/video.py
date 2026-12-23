"""Probe videos with system or verified app-local FFmpeg tools.

Video uses `ffmpeg` and `ffprobe` subprocesses. The bundled or checksum-verified app-local build
is used, or installed locally on demand. External tool overrides and system discovery are disabled
pending verified-local path handling.

A video is accepted only in an MP4 or QuickTime, Matroska or WebM, or AVI container, with a video
stream that has a size and a duration. Its facts are what the Source records: the size as it is
shown (a rotation of 90 or 270 degrees swaps width and height, as an image's orientation does), the
duration and the average frame rate.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import zipfile
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from backend.infrastructure.media.ffmpeg_generations import (
    InvalidGenerationPointer,
    selected_generation,
)
from backend.infrastructure.media.ffmpeg_install import (
    InstallerBusyError,
    _download_and_install_locked,
    installation_lock,
)
from backend.infrastructure.media.ffmpeg_pins import hold_pinned_files, verify_pinned_files
from backend.infrastructure.media.ffmpeg_recovery import reset_repair
from backend.infrastructure.storage.local_path import local_target

FFMPEG_DIR_ENV = "FACEIDENTIFY_FFMPEG_DIR"
MANIFEST = "SHA256SUMS"  # `<sha-256>  <file name>` per line, written when the tools were installed
_verified: set[Path] = set()  # the folders whose files matched their manifest, once per process
_install_lock = threading.Lock()
PROBE_TIMEOUT_SECONDS = 60
# (no console window flashes up when the desktop app runs a tool; the flag exists only on Windows)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# A file is sent here by its name; its content then has to be one of these containers. Each family
# is what ffprobe calls it, and its MIME type follows the name where the family has two.
VIDEO_SUFFIXES = frozenset({".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"})
_FAMILIES = {
    "mov,mp4,m4a,3gp,3g2,mj2": {".mov": "video/quicktime", "": "video/mp4"},
    "matroska,webm": {".webm": "video/webm", "": "video/x-matroska"},
    "avi": {"": "video/x-msvideo"},
}


class VideoError(Exception):
    """A file that cannot be imported as a video."""


class UnsupportedVideoError(VideoError):
    """Not a video in a supported container, or no video stream in it."""


class CorruptVideoError(VideoError):
    """A file named as a video that ffprobe cannot read."""


class MediaToolsMissingError(Exception):
    """Usable ffmpeg and ffprobe tools are unavailable. `advice`: what a person can do about it
    (the message itself may name private paths and is never shown)."""

    advice = "Check your connection or security software, then retry."


class MediaToolsOverrideError(MediaToolsMissingError):
    advice = f"Remove the {FFMPEG_DIR_ENV} setting, which is not supported, and restart."


class MediaToolsBusyError(MediaToolsMissingError):
    advice = "It is being installed now. Try again in a few minutes."


@dataclass(frozen=True, slots=True)
class MediaTools:
    ffmpeg: Path
    ffprobe: Path
    state_root: Path | None = None
    protected: bool = False


@contextmanager
def runtime_guard(tools: MediaTools) -> Iterator[None]:
    """Hold pinned runtime files while a child uses them."""
    if not tools.protected:
        yield
        return
    stack = ExitStack()
    try:
        stack.enter_context(hold_pinned_files(tools.ffmpeg.parent))
    except (OSError, ValueError) as error:
        raise MediaToolsMissingError("FFmpeg runtime is unavailable or invalid") from error
    with stack:
        yield


def execution_options(tools: MediaTools) -> dict[str, Any]:
    """Use a local Windows system directory and avoid PATH/CWD-provided libraries."""
    if not tools.protected:
        return {}
    system_root = os.environ.get("SystemRoot")
    if not system_root:
        raise MediaToolsMissingError("Windows system directory is unavailable")
    system = local_target(Path(system_root) / "System32")
    if system is None or not system.is_dir():
        raise MediaToolsMissingError("Windows system directory is not local")
    environment = dict(os.environ)
    environment["PATH"] = str(system)
    environment.pop("FFREPORT", None)
    return {"cwd": str(system), "env": environment}


def record_successful_use(tools: MediaTools) -> None:
    """Clear the repair budget after a verified runtime successfully processes a request."""
    if tools.state_root is None:
        return
    try:
        with installation_lock(tools.state_root):
            runtime = tools.state_root / "runtime"
            if selected_generation(runtime) == tools.ffmpeg.parent:
                reset_repair(runtime)
    except (OSError, UnicodeError, ValueError):
        # Retaining the budget is safer than turning successful media work into a failure.
        return


def check_tool_versions(tools: MediaTools) -> None:
    """Verify both pinned executables can start before reporting an explicit retry as ready."""
    try:
        with runtime_guard(tools):
            for executable in (tools.ffmpeg, tools.ffprobe):
                subprocess.run(
                    [str(executable), "-version"],
                    capture_output=True,
                    check=True,
                    timeout=10,
                    creationflags=NO_WINDOW,
                    **execution_options(tools),
                )
    except (OSError, subprocess.SubprocessError) as error:
        raise MediaToolsMissingError("FFmpeg runtime cannot start") from error
    record_successful_use(tools)


@dataclass(frozen=True, slots=True)
class VideoFacts:
    mime_type: str
    width: int  # as it is shown: the rotation is applied
    height: int
    duration_ms: int
    frame_rate: Fraction | None  # the average rate; None when the file does not say
    rotation: int  # degrees, one of 0, 90, 180, 270


def is_video_name(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_SUFFIXES


def _bundled_directory() -> Path | None:
    """The `ffmpeg` folder the installer puts beside the frozen backend's own folder, if this is
    that frozen backend (an installed application) and the folder is there."""
    if not getattr(sys, "frozen", False):
        return None
    beside = Path(sys.executable).parent.parent / "ffmpeg"
    local = local_target(beside) if os.name == "nt" else None
    return local if local is not None and local.is_dir() else None


def media_tools(local_state_root: Path, environ: Mapping[str, str] | None = None) -> MediaTools:
    """Use a pinned bundled or app-local runtime, installing one if necessary."""
    environment = os.environ if environ is None else environ
    given = environment.get(FFMPEG_DIR_ENV)
    if given:
        raise MediaToolsOverrideError("FFmpeg tool overrides are not supported")
    if os.name == "nt":
        if not local_state_root.is_absolute():
            raise MediaToolsMissingError("FFmpeg state root must be an absolute local path")
        local_state = local_target(local_state_root)
        if local_state is None:
            raise MediaToolsMissingError("FFmpeg state root is not a verified local path")
        local_state_root = local_state
    suffix = ".exe" if os.name == "nt" else ""
    runtime = local_state_root / "runtime"
    last_error = MediaToolsMissingError("FFmpeg is unavailable")
    bundled = _bundled_directory()
    if bundled is not None:
        try:
            verify_pinned_files(bundled)
            return MediaTools(bundled / f"ffmpeg{suffix}", bundled / f"ffprobe{suffix}", None, True)
        except (OSError, UnicodeError, ValueError) as error:
            last_error = MediaToolsMissingError(str(error))
    try:
        selected = selected_generation(runtime)
    except InvalidGenerationPointer as error:
        selected = None
        last_error = MediaToolsMissingError(str(error))
    except (OSError, UnicodeError, ValueError) as error:
        raise MediaToolsMissingError("Invalid FFmpeg generation pointer") from error
    if selected is not None:
        try:
            verify_pinned_files(selected)
            return MediaTools(
                selected / f"ffmpeg{suffix}", selected / f"ffprobe{suffix}", local_state_root, True
            )
        except (MediaToolsMissingError, OSError, UnicodeError, ValueError) as error:
            last_error = MediaToolsMissingError(str(error))
    if os.name != "nt":
        raise last_error
    try:
        with _install_lock, installation_lock(local_state_root):
            try:
                selected = selected_generation(runtime)
                replace = selected is not None
            except InvalidGenerationPointer:
                selected = None
                replace = True
            if selected is not None:
                try:
                    verify_pinned_files(selected)
                    return MediaTools(
                        selected / f"ffmpeg{suffix}",
                        selected / f"ffprobe{suffix}",
                        local_state_root,
                        True,
                    )
                except (OSError, ValueError):
                    pass
            directory = _download_and_install_locked(local_state_root, replace=replace)
            verify_pinned_files(directory)
    except (OSError, ValueError, zipfile.BadZipFile, MediaToolsMissingError) as error:
        message = f"{last_error}; FFmpeg installation failed: {error}"
        if isinstance(error, InstallerBusyError):
            raise MediaToolsBusyError(message) from error
        raise MediaToolsMissingError(message) from error
    return MediaTools(
        directory / f"ffmpeg{suffix}", directory / f"ffprobe{suffix}", local_state_root, True
    )


def _system_tools(path: str) -> MediaTools | None:
    if not path:
        return None
    ffmpeg, ffprobe = shutil.which("ffmpeg", path=path), shutil.which("ffprobe", path=path)
    if not ffmpeg or not ffprobe or Path(ffmpeg).parent != Path(ffprobe).parent:
        return None
    try:
        for exe in (ffmpeg, ffprobe):
            subprocess.run(
                [exe, "-version"],
                capture_output=True,
                check=True,
                timeout=10,
                creationflags=NO_WINDOW,
            )
        checks = [
            (ffmpeg, "-filters", {"fps", "scale"}),
            (ffmpeg, "-encoders", {"ppm"}),
            (ffmpeg, "-muxers", {"image2pipe"}),
            (ffprobe, "-demuxers", {"avi", "matroska", "mov"}),
            (ffmpeg, "-decoders", {"h264", "hevc", "mpeg4", "vp8", "vp9", "av1"}),
        ]
        if os.name == "nt":
            checks.append((ffmpeg, "-demuxers", {"dshow"}))
        for exe, option, required in checks:
            result = subprocess.run(
                [exe, "-hide_banner", option],
                capture_output=True,
                check=True,
                timeout=10,
                creationflags=NO_WINDOW,
            )
            reported: set[str] = set()
            for line in result.stdout.decode("utf-8", errors="replace").splitlines():
                for token in line.split()[1:3]:
                    reported.update(token.split(","))
            if not required.issubset(reported):
                return None
    except (OSError, subprocess.SubprocessError):
        return None
    return MediaTools(Path(ffmpeg), Path(ffprobe))


def _check_manifest(directory: Path, *, required: bool) -> None:
    """Before the tools are first used, every file the manifest lists must still have its hash (a
    damaged or swapped file is refused). The manifest itself is required of the shipped and the
    machine-local folders, so deleting it does not switch the check off; only a folder the
    developer names with `FACEIDENTIFY_FFMPEG_DIR` may go without one."""
    manifest = directory / MANIFEST
    if directory in _verified:
        return
    if not manifest.is_file():
        if required:
            raise MediaToolsMissingError(f"{directory} has no {MANIFEST} to check its files by")
        return
    checked: set[str] = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition("  ")
        file = directory / Path(name).name  # (a name in the manifest never leaves the folder)
        if not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            raise MediaToolsMissingError(f"{name or line} in {directory} does not match its hash")
        checked.add(file.name.casefold())
    suffix = ".exe" if os.name == "nt" else ""
    required_names = {f"ffmpeg{suffix}", f"ffprobe{suffix}"}
    required_names.update(file.name.casefold() for file in directory.glob("*.dll"))
    if not required_names.issubset(checked):
        raise MediaToolsMissingError(f"{directory} has incomplete {MANIFEST}")
    _verified.add(directory)


def probe_video(tools: MediaTools, path: Path) -> VideoFacts:
    """Read a video's facts. Raises `UnsupportedVideoError` or `CorruptVideoError`."""
    try:
        with runtime_guard(tools):
            completed = subprocess.run(
                [str(tools.ffprobe), "-v", "error", "-print_format", "json"]
                + ["-show_format", "-show_streams", str(path)],
                capture_output=True,
                timeout=PROBE_TIMEOUT_SECONDS,
                check=False,
                creationflags=NO_WINDOW,
                **execution_options(tools),
            )
    except subprocess.TimeoutExpired as error:
        raise CorruptVideoError(f"{path.name} took too long to read") from error
    except OSError as error:  # the configured ffprobe cannot be started
        raise MediaToolsMissingError(f"ffprobe cannot run: {error}") from error
    if completed.returncode != 0:
        raise CorruptVideoError(f"{path.name} could not be read")
    try:
        facts = video_facts(json.loads(completed.stdout), path.suffix.lower())
    except (ValueError, TypeError, KeyError, AttributeError) as error:  # (output we cannot use)
        raise CorruptVideoError(f"{path.name} gave facts that cannot be read") from error
    record_successful_use(tools)
    return facts


def video_facts(probe: Mapping[str, Any], suffix: str) -> VideoFacts:
    """The facts from ffprobe's JSON (`-show_format -show_streams`)."""
    family = _FAMILIES.get(probe.get("format", {}).get("format_name", ""))
    stream = next(
        (
            s
            for s in probe.get("streams", [])
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if family is None or stream is None:
        raise UnsupportedVideoError("not a video in a supported container")
    width, height = int(stream.get("width", 0)), int(stream.get("height", 0))
    seconds = float(probe["format"].get("duration") or stream.get("duration") or 0)
    if width <= 0 or height <= 0 or seconds <= 0:
        raise CorruptVideoError("the video has no size or no duration")
    rotation = _rotation(stream)
    if rotation in (90, 270):
        width, height = height, width
    return VideoFacts(
        mime_type=family.get(suffix, family[""]),
        width=width,
        height=height,
        duration_ms=round(seconds * 1000),
        frame_rate=_rate(stream.get("avg_frame_rate")) or _rate(stream.get("r_frame_rate")),
        rotation=rotation,
    )


def _rotation(stream: Mapping[str, Any]) -> int:
    for side_data in stream.get("side_data_list", []):
        if "rotation" in side_data:
            return round(float(side_data["rotation"]) / 90) * 90 % 360
    return 0


def _rate(value: str | None) -> Fraction | None:
    """`"30000/1001"` as a fraction; None for a missing or zero rate (`"0/0"`)."""
    numerator, _, denominator = (value or "0/0").partition("/")
    if int(numerator or 0) <= 0 or int(denominator or 0) <= 0:
        return None
    return Fraction(int(numerator), int(denominator))
