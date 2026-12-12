"""Publish distinct FFmpeg generations without removing previously selected paths."""

import os
import re
import sys
import uuid
from pathlib import Path

from backend.infrastructure.storage.local_path import local_target

_GENERATION = re.compile(r"[0-9a-f]{32}\Z")


class InvalidGenerationPointer(ValueError):
    """The local pointer contents cannot name a generation."""


def selected_generation(runtime: Path) -> Path | None:
    """Read the active generation name, refusing anything other than a generated identifier."""
    pointer_path = runtime / "ffmpeg-current"
    if sys.platform == "win32" and local_target(pointer_path) is None:
        raise ValueError("FFmpeg generation pointer is not local")
    try:
        with pointer_path.open("rb") as pointer:
            name = pointer.read(33).decode("ascii")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError as error:
        raise InvalidGenerationPointer("Invalid FFmpeg generation pointer") from error
    if not _GENERATION.fullmatch(name):
        raise InvalidGenerationPointer("Invalid FFmpeg generation pointer")
    generation = runtime / "ffmpeg-generations" / name
    if sys.platform == "win32" and local_target(generation) is None:
        raise ValueError("FFmpeg generation is not local")
    return generation


def selected_for_replacement(runtime: Path) -> Path | None:
    """Allow replacement of malformed pointer contents while retaining locality failures."""
    try:
        return selected_generation(runtime)
    except InvalidGenerationPointer:
        return None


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
