"""Publish distinct FFmpeg generations without removing previously selected paths."""

import os
import re
import uuid
from pathlib import Path

_GENERATION = re.compile(r"[0-9a-f]{32}\Z")


def selected_generation(runtime: Path) -> Path | None:
    """Read the active generation name, refusing anything other than a generated identifier."""
    try:
        with (runtime / "ffmpeg-current").open("rb") as pointer:
            name = pointer.read(33).decode("ascii")
    except FileNotFoundError:
        return None
    if not _GENERATION.fullmatch(name):
        raise ValueError("Invalid FFmpeg generation pointer")
    return runtime / "ffmpeg-generations" / name


def publish_generation(runtime: Path, staging: Path) -> Path:
    """Move verified staged files into a fresh generation and atomically select it.

    The caller holds the installation lock. This prevents installers from replacing a
    selected generation; it does not protect against other processes mutating the files.
    """
    generations = runtime / "ffmpeg-generations"
    generations.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex
    target = generations / name
    staging.rename(target)
    pointer = runtime / f".ffmpeg-current-{name}"
    output = pointer.open("x", encoding="ascii")
    try:
        with output:
            output.write(name)
            output.flush()
            os.fsync(output.fileno())
        os.replace(pointer, runtime / "ffmpeg-current")
    finally:
        pointer.unlink(missing_ok=True)
    return target
