"""Explicit user retry for the pinned FFmpeg runtime."""

from fastapi import APIRouter
from pydantic import BaseModel

from backend.api.dependencies import Library
from backend.api.errors import ApiError
from backend.infrastructure.media.ffmpeg_install import installation_lock
from backend.infrastructure.media.ffmpeg_recovery import reset_repair
from backend.infrastructure.media.video import (
    MediaToolsMissingError,
    check_tool_versions,
    media_tools,
)

router = APIRouter(prefix="/runtime/ffmpeg", tags=["runtime"])


class FfmpegRetryResult(BaseModel):
    available: bool


@router.post("/retry")
def retry_ffmpeg(library: Library) -> FfmpegRetryResult:
    root = library.roots.local_state_root
    try:
        with installation_lock(root):
            reset_repair(root / "runtime")
        tools = media_tools(root, {})
        check_tool_versions(tools)
    except (MediaToolsMissingError, OSError):
        raise ApiError(
            503,
            "MEDIA_TOOLS_UNAVAILABLE",
            "Video and camera support is unavailable. Check security software and retry.",
        ) from None
    return FfmpegRetryResult(available=True)
