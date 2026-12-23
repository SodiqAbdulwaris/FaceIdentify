"""Persist the automatic FFmpeg repair budget under the installation lock."""

import os
import uuid
from pathlib import Path

MAX_AUTOMATIC_REPAIRS = 2


class RepairBudgetExhausted(OSError):
    """Automatic repair stopped; the user must explicitly retry."""


def claim_repair(runtime: Path) -> int:
    """Record one attempt before it starts. Caller holds the cross-process installer lock."""
    budget = runtime / "ffmpeg-repair-attempts"
    try:
        with budget.open("rb") as stream:
            data = stream.read(2)
    except FileNotFoundError:
        count = 0
    else:
        if data not in (b"1", b"2"):
            raise OSError("FFmpeg repair state is invalid; explicit retry is required")
        count = int(data)
    if count >= MAX_AUTOMATIC_REPAIRS:
        raise RepairBudgetExhausted(
            "FFmpeg is unavailable after two repairs. Check security software and retry explicitly."
        )
    _record(runtime, count + 1)
    return count + 1


def return_repair(runtime: Path, claimed: int) -> None:
    """Take back the attempt `claim_repair` numbered `claimed`: it was stopped, it did not fail."""
    if claimed > 1:
        _record(runtime, claimed - 1)
    else:
        reset_repair(runtime)


def _record(runtime: Path, count: int) -> None:
    budget = runtime / "ffmpeg-repair-attempts"
    runtime.mkdir(parents=True, exist_ok=True)
    temporary = runtime / f".ffmpeg-repair-{uuid.uuid4().hex}"
    with temporary.open("xb") as stream:
        try:
            stream.write(str(count).encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, budget)
    finally:
        temporary.unlink(missing_ok=True)


def reset_repair(runtime: Path) -> None:
    """Reset after verified use or an explicit user retry, under the installer lock."""
    (runtime / "ffmpeg-repair-attempts").unlink(missing_ok=True)
