"""HEIC and HEIF photographs: recognised and measured here, decoded by the pinned FFmpeg.

Pillow cannot read HEIC, and the packages that add it ship with libx265 (GPL), which the product
does not take (`docs/research/licensing-and-commercialization.md`, section 4.2). The pinned LGPL
FFmpeg already reads HEVC, joins the tiles of a photograph taken by a phone and applies its
rotation and mirroring, so it decodes a HEIC to an uncompressed BMP, which Pillow then reads like
any other picture. FFmpeg's own rotation is the only one: the EXIF orientation of a HEIF file is
not applied (the HEIF standard says the `irot` and `imir` properties are the orientation).

Before anything is decoded, the size is read from the file's own boxes (the `ispe` property of the
primary image), so the caller can refuse a picture of too many pixels without starting FFmpeg.
FFmpeg reads the picture from a file in a private temporary folder: it cannot seek in a pipe, which
HEIF needs. The file is removed when FFmpeg ends.
"""

import subprocess
import tempfile
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

from backend.infrastructure.media.video import (
    NO_WINDOW,
    MediaTools,
    MediaToolsMissingError,
    execution_options,
    record_successful_use,
    runtime_guard,
)

# The brands of a HEIF file whose still pictures are HEVC, named as its major or a compatible brand.
# (`mif1` and `msf1` alone do not say which codec: an AVIF has them too. `hevc`, `hevx`, `hevm` and
# `hevs` name image sequences, which have no primary picture to show.)
HEIC_BRANDS = (b"heic", b"heix", b"heim", b"heis")
# A phone picture decodes in a second; a file that keeps FFmpeg longer than this is not one.
CONVERT_TIMEOUT_SECONDS = 120
_FTYP_READ_LIMIT = 4096  # (a real `ftyp` box lists a handful of brands)
_CHUNK = 1024 * 1024

# (the bytes of a HEIC, the most pixels it may have) -> a BMP of the upright picture.
HeicConverter = Callable[[bytes, int], bytes | bytearray]


class HeicError(ValueError):
    """A file that names itself a HEIC but cannot be read as one."""


class HeicTooLargeError(HeicError):
    """A picture that decodes to more pixels than the caller allows."""


def ftyp_brands(data: bytes | bytearray) -> list[bytes]:
    """The major brand and the compatible brands of a leading ISO-BMFF `ftyp` box, read within the
    box's own size and at most 4 KiB; empty if the data does not begin with one."""
    if data[4:8] != b"ftyp":
        return []
    end = min(int.from_bytes(data[:4], "big"), len(data), _FTYP_READ_LIMIT)
    return [bytes(data[8:12])] + [bytes(data[at : at + 4]) for at in range(16, end - 3, 4)]


def names_heic(data: bytes) -> bool:
    return any(brand in HEIC_BRANDS for brand in ftyp_brands(data))


class _Boxes:
    """The boxes of one container, read with every size checked against the container's end."""

    def __init__(self, data: bytes, start: int, end: int) -> None:
        self.data, self.start, self.end = data, start, end

    def __iter__(self) -> Iterator[tuple[bytes, int, int]]:
        at = self.start
        while at < self.end:
            if self.end - at < 8:
                raise HeicError("a box is cut short")
            size, kind, head = (
                int.from_bytes(self.data[at : at + 4], "big"),
                self.data[at + 4 : at + 8],
                8,
            )
            if size == 1:
                if self.end - at < 16:
                    raise HeicError("a box is cut short")
                size, head = int.from_bytes(self.data[at + 8 : at + 16], "big"), 16
            elif size == 0:
                size = self.end - at
            if size < head or at + size > self.end:
                raise HeicError("a box is larger than what holds it")
            yield kind, at + head, at + size
            at += size

    def first(self, kind: bytes) -> tuple[int, int] | None:
        return next(((a, b) for k, a, b in self if k == kind), None)


def _number(data: bytes, at: int, size: int, end: int) -> int:
    if at + size > end:
        raise HeicError("a box is cut short")
    return int.from_bytes(data[at : at + size], "big")


def stored_size(data: bytes) -> tuple[int, int]:
    """The width and height stored for the primary picture (before its rotation), read from the
    `meta` box: the primary item's `ispe` property. Nothing is decoded."""
    meta = _Boxes(data, 0, len(data)).first(b"meta")
    if meta is None:
        raise HeicError("no meta box")
    inside = _Boxes(data, meta[0] + 4, meta[1])  # (a full box: version and flags come first)
    pitm, iprp = inside.first(b"pitm"), inside.first(b"iprp")
    if pitm is None or iprp is None:
        raise HeicError("no primary item")
    primary = _number(
        data, pitm[0] + 4, 2 if _number(data, pitm[0], 1, pitm[1]) == 0 else 4, pitm[1]
    )
    properties = _Boxes(data, *iprp)
    ipco, ipma = properties.first(b"ipco"), properties.first(b"ipma")
    if ipco is None or ipma is None:
        raise HeicError("no item properties")
    index = _associated(data, ipma, primary)
    found = [(kind, a, b) for kind, a, b in _Boxes(data, *ipco)]
    for position in index:
        if 1 <= position <= len(found) and found[position - 1][0] == b"ispe":
            _, start, end = found[position - 1]
            width = _number(data, start + 4, 4, end)
            height = _number(data, start + 8, 4, end)
            if width > 0 and height > 0:
                return width, height
    raise HeicError("the primary item has no size")


def _associated(data: bytes, ipma: tuple[int, int], item: int) -> list[int]:
    """The property numbers `ipma` gives to `item` (an entry it does not have gives none)."""
    start, end = ipma
    version, wide = _number(data, start, 1, end), _number(data, start + 3, 1, end) & 1
    at = start + 8
    for _ in range(_number(data, start + 4, 4, end)):
        size = 2 if version == 0 else 4
        entry, count = _number(data, at, size, end), _number(data, at + size, 1, end)
        at += size + 1
        step = 2 if wide else 1
        numbers = [
            _number(data, at + step * n, step, end) & (0x7FFF if wide else 0x7F)
            for n in range(count)
        ]
        at += step * count
        if entry == item:
            return numbers
    return []


def ffmpeg_converter(tools: Callable[[], MediaTools]) -> HeicConverter:
    """A converter that runs the pinned FFmpeg found by `tools` (when a picture needs it)."""

    def convert(data: bytes, max_pixels: int) -> bytes | bytearray:
        return _convert(tools(), data, max_pixels)

    return convert


def _convert(tools: MediaTools, data: bytes, max_pixels: int) -> bytes | bytearray:
    # A 24-bit BMP pads each row to four bytes, so it is under four bytes a pixel and a header.
    limit = 4 * max_pixels + 4096
    # (a scanner holding the file a moment too long must not turn a good decode into an error)
    with tempfile.TemporaryDirectory(
        prefix="faceidentify-heic-", ignore_cleanup_errors=True
    ) as folder:
        source = Path(folder) / "picture.heic"
        source.write_bytes(data)
        command = [str(tools.ffmpeg), "-hide_banner", "-nostdin", "-v", "error", "-threads", "1"]
        # (no single allocation over what the largest allowed picture needs, even as 16-bit 4:4:4)
        command += ["-max_alloc", str(8 * max_pixels + 1024 * 1024)]
        command += ["-protocol_whitelist", "file", "-i", str(source), "-an", "-sn", "-dn"]
        command += [
            "-frames:v",
            "1",
            "-pix_fmt",
            "bgr24",
            "-c:v",
            "bmp",
            "-f",
            "image2pipe",
            "pipe:1",
        ]
        with runtime_guard(tools):
            try:
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                    **execution_options(tools),
                )
            except OSError as error:
                raise MediaToolsMissingError("FFmpeg cannot start") from error
            assert process.stdout is not None
            stopper = threading.Timer(CONVERT_TIMEOUT_SECONDS, process.kill)
            stopper.start()
            try:
                picture = bytearray()
                while chunk := process.stdout.read(_CHUNK):
                    picture += chunk
                    if len(picture) > limit:
                        raise HeicTooLargeError("the picture decodes to more pixels than allowed")
                if process.wait() != 0 or not picture:
                    raise HeicError("the picture could not be decoded")
            finally:
                stopper.cancel()
                if process.poll() is None:
                    process.kill()
                process.wait()
                process.stdout.close()
        record_successful_use(tools)
    return picture
