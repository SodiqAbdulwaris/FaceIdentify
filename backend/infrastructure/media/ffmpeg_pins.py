"""File hashes derived from the pinned FFmpeg archive, not its runtime manifest."""

import hashlib
import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from backend.infrastructure.storage.local_handle import open_local_file
from backend.infrastructure.storage.local_path import local_target

# Regenerate only from the SHA256-pinned archive when deliberately updating that build.
FILES = {
    "swresample-7.dll": "12b907ddfff765e10c3b7da1a7985513dc9282c08953259f337f952f7b8a9f2a",
    "swscale-10.dll": "40c20c66f9bdf08a79453056bd40293ff234927e8c4a1bae5fafdcf97da3be42",
    "avutil-61.dll": "cb50cdee16a5031090330997b51c016fe7788487150cd07fa20ddbda4d108d09",
    "ffprobe.exe": "d339923de7cd0827f634fe4faba661bdbf384dab1e36c2224c51673193537a44",
    "avfilter-12.dll": "a56c3f9b6becf4809ee63f85fe1120bbbece56dd2ad700cf2403f8c36499ed4a",
    "avcodec-63.dll": "c20d1a5b282a83b5bc586b65b23cf4837d83c2caa3b4dd4863ede2dd0f1858b5",
    "ffmpeg.exe": "ac68fc6b9c30b7378b54afccc7e9eff84b318ba1e876d9ab85c8b8cc1dd7e4ea",
    "avformat-63.dll": "7c13073a52f7ad76cfc1c7e76d782e89d88c1155cf2500c3320d034b507605f6",
    "avdevice-63.dll": "a806e0c109646c3dacdfadbf2a9bb33b1e8e4fa8b1d49b6e27c025e27f12ee60",
    "LICENSE.txt": "da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768",
}


@contextmanager
def hold_pinned_files(directory: Path) -> Iterator[None]:
    """Hold verified files and their ancestors open until the caller finishes using them.

    This does not validate extra directory entries, loader search paths, or the path used by
    process creation. Those remain the caller's responsibility.
    """
    with ExitStack() as stack:
        for name, expected in FILES.items():
            stream, _ = stack.enter_context(open_local_file(directory / name))
            digest = hashlib.sha256()
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
            if digest.hexdigest() != expected:
                raise ValueError("FFmpeg package does not match pinned contents")
        yield


def verify_pinned_files(directory: Path) -> None:
    """Check the complete executable, library and notice set against independent pins.

    This checks contents only. Callers must separately guarantee local paths and protect
    verified files against replacement before execution.
    """
    if sys.platform == "win32" and local_target(directory) is None:
        raise ValueError("FFmpeg package directory is not local")
    files = {item.name: item for item in directory.iterdir() if item.name != "SHA256SUMS"}
    if set(files) != set(FILES):
        raise ValueError("FFmpeg package has an unexpected file set")
    for name, expected in FILES.items():
        path = files[name]
        if sys.platform == "win32" and local_target(path) is None:
            raise ValueError("FFmpeg package file is not local")
        if path.is_symlink() or not path.is_file():
            raise ValueError("FFmpeg package contains a non-regular file")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("FFmpeg package does not match pinned contents")
