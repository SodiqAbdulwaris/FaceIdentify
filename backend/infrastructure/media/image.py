"""Decoding still images (API and Contracts.md section 38; Architecture section 19).

An image is accepted only if it is a JPEG, a PNG, a BMP, a WebP or an AVIF, and only after its
header has been read and its size checked against a limit the caller chooses, so an image that
would be huge once decoded is refused before any pixel is allocated. What comes out is the
canonical form the ML worker takes as input: RGB, `uint8`, height by width by channel, contiguous,
with the camera's orientation (EXIF) already applied. Pillow decodes; NumPy holds the result.
Model-specific preprocessing (size, ordering, normalisation) is not here: it belongs to a versioned
contract of the model that needs it.

Everything that is not plain 8-bit colour is converted to three 8-bit channels: alpha is dropped,
palettes and greys are expanded, and 16-bit grey is scaled (Pillow's own conversion would clip it).
An animated image yields its first frame.

Limits. `max_pixels` bounds the pixels of one image, and Pillow's own decompression-bomb guard is
left in force as a ceiling above it (about 179 million pixels), turned into `ImageTooLargeError`;
the guard is a process-wide setting and is not touched here. Nothing bounds the number of *bytes*
handed over: the caller, which already holds them, bounds the file it reads. Decoding peaks at a
few times `max_pixels * 3` bytes (Pillow's buffer, the converted copy, then the caller's copy into
shared memory), which is worth knowing when choosing `max_pixels`.
"""

import io
import math
import re
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO

import numpy as np
from numpy.typing import NDArray
from PIL import AvifImagePlugin, Image, ImageOps, UnidentifiedImageError

FORMATS = ("JPEG", "PNG", "BMP", "WEBP", "AVIF")
MIME_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "BMP": "image/bmp",
    "WEBP": "image/webp",
    "AVIF": "image/avif",
}
_SIXTEEN_BIT_GREY = "I;16"  # (what Pillow calls a 16-bit grey PNG, the only such input)
# How four of the formats begin (a WebP is a RIFF container naming WEBP at byte 8). A file that
# begins like one of them, or like an AVIF (`_names_avif`), but cannot be opened is damaged; any
# other is simply not ours.
_SIGNATURES = re.compile(rb"\x89PNG\r\n\x1a\n|\xff\xd8|BM|RIFF....WEBP", re.DOTALL)
_AVIF_BRANDS = (b"avif", b"avis")
_FTYP_READ_LIMIT = 4096  # (a real `ftyp` box lists a handful of brands)

# libavif would otherwise start one decoding thread per CPU for every image; every other decoder
# here uses one thread, and the callers bound how many images are decoded at once. (Pillow reads
# this setting each time it opens an AVIF.)
AvifImagePlugin.DEFAULT_MAX_THREADS = 1


# What Pillow raises for a damaged image. The AVIF reader (libavif) reports a failed decode as a
# RuntimeError, which the others never raise.
_DECODER_ERRORS = (OSError, ValueError, SyntaxError, RuntimeError)


def _names_avif(data: bytes) -> bool:
    """Whether `data` begins with an ISO-BMFF `ftyp` box listing the avif or avis brand, as its
    major brand (byte 8) or as a compatible one (4-byte names after the 4-byte minor version). A
    HEIF photograph has an `ftyp` box too, without these brands, so it stays "not ours"."""
    if data[4:8] != b"ftyp":
        return False
    end = min(int.from_bytes(data[:4], "big"), len(data), _FTYP_READ_LIMIT)
    brands = [data[8:12]] + [data[at : at + 4] for at in range(16, end - 3, 4)]
    return any(brand in _AVIF_BRANDS for brand in brands)


class ImageError(ValueError):
    """An image that cannot be used."""


class UnsupportedImageError(ImageError):
    """Not a JPEG, PNG, BMP, WebP or AVIF."""


class CorruptImageError(ImageError):
    """It says it is one of the five, but it cannot be read as one."""


class ImageTooLargeError(ImageError):
    """More pixels than the caller allows (or than Pillow's own ceiling does)."""


@dataclass(frozen=True, slots=True)
class ImageHeader:
    format: str  # JPEG, PNG, BMP, WEBP or AVIF
    mime_type: str
    width: int  # as stored: the camera's orientation is not applied to these
    height: int


@dataclass(frozen=True, slots=True)
class DecodedImage:
    pixels: NDArray[np.uint8]  # RGB, height x width x 3, contiguous, read-only
    header: ImageHeader

    @property
    def height(self) -> int:
        return int(self.pixels.shape[0])

    @property
    def width(self) -> int:
        return int(self.pixels.shape[1])


@contextmanager
def _pillow_warnings_that_are_not_ours() -> Iterator[None]:
    """Pillow warns about two things that are not problems here (and a warning treated as an error
    would turn either into an exception): an image between its size limit and twice it, where the
    caller's limit decides; and damaged EXIF, where the picture is still a picture and simply has
    no orientation applied. Pillow reads EXIF both when it opens a JPEG and when it transposes."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)
        warnings.filterwarnings("ignore", message="Corrupt EXIF", category=UserWarning)
        yield


def read_at_most(stream: BinaryIO, limit: int) -> bytes:
    """All of `stream`, or one byte more than `limit` if it is longer, so the caller can tell. Read
    a part at a time: `read(limit + 1)` would reserve room for the whole limit, however small the
    file is (about 125 ms for the 500 MB an image may have)."""
    data = bytearray()
    while chunk := stream.read(min(1024 * 1024, limit + 1 - len(data))):
        data += chunk
    return bytes(data)


def _open(data: bytes) -> Image.Image:
    """Open lazily: this reads the header and nothing else."""
    try:
        with _pillow_warnings_that_are_not_ours():
            return Image.open(io.BytesIO(data), formats=list(FORMATS))
    except Image.DecompressionBombError:
        raise ImageTooLargeError("the image is larger than the decoder will ever open") from None
    except UnidentifiedImageError:
        # Pillow says this both for a format it does not know and for one of the five whose header
        # is cut short or damaged, so the signature decides which it was.
        if _SIGNATURES.match(data) or _names_avif(data):
            raise CorruptImageError("the image header is cut short or damaged") from None
        raise UnsupportedImageError("not a JPEG, PNG, BMP, WebP or AVIF image") from None
    except _DECODER_ERRORS as error:
        raise CorruptImageError(
            f"the image header cannot be read ({type(error).__name__})"
        ) from error


def _header_of(image: Image.Image) -> ImageHeader:
    assert image.format is not None  # (opened from bytes, so Pillow identified a format)
    width, height = image.size
    return ImageHeader(image.format, MIME_TYPES[image.format], width, height)


def read_header(data: bytes) -> ImageHeader:
    """The format and stored size of an image, without decoding it."""
    return _header_of(_open(data))


def _to_rgb(image: Image.Image) -> NDArray[np.uint8]:
    if image.mode == _SIXTEEN_BIT_GREY:
        grey = np.asarray(image, dtype=np.uint32)
        scaled = ((grey * 255 + 32767) // 65535).astype(np.uint8)  # (rounded, not clipped)
        stacked = np.stack([scaled] * 3, axis=-1)
        stacked.flags.writeable = False
        return stacked
    colour = image if image.mode == "RGB" else image.convert("RGB")
    colour.load()
    # All of it in one go: `np.asarray(image)` joins hundreds of small pieces, and a 12 MP
    # photograph takes 74 ms instead of 20. The array is read-only and does not use Pillow's memory.
    encoder = Image._getencoder("RGB", "raw", ("RGB",))
    encoder.setimage(colour.im, (0, 0, *colour.size))
    _, status, pixels = encoder.encode(colour.width * colour.height * 3)
    assert status == 1  # (finished: the buffer holds exactly the image)
    return np.frombuffer(pixels, np.uint8).reshape(colour.height, colour.width, 3)


def decode_image(
    data: bytes,
    *,
    max_pixels: int,
    scale: float = 1.0,
    part: tuple[float, float, float, float] | None = None,
) -> DecodedImage:
    """Decode an image to RGB. `max_pixels` has no default: it bounds the memory one image may
    take, which is the caller's measured choice. The size is checked from the header, before any
    pixel exists. With `scale`, a JPEG may be decoded smaller (which is several times quicker), but
    never under that share of its size. With `part` (left, top, right and bottom, from 0 to 1 of the
    upright image) only that much of it is kept."""
    image = _open(data)
    header = _header_of(image)
    if header.width * header.height > max_pixels:
        raise ImageTooLargeError(
            f"{header.width} by {header.height} pixels is more than the {max_pixels} allowed"
        )
    try:
        with _pillow_warnings_that_are_not_ours():
            if scale < 1:  # (the other formats have no smaller decoding, and ignore this)
                size = math.ceil(header.width * scale), math.ceil(header.height * scale)
                image.draft(None, size)
            ImageOps.exif_transpose(image, in_place=True)  # (else it copies one that is upright)
            if part is not None:
                wide, high = image.size
                # (edges rounded first, so float noise such as 140.00000000000003 is not a pixel)
                x0, y0, x1, y1 = (
                    round(edge * side, 6) for edge, side in zip(part, (wide, high) * 2, strict=True)
                )
                left, top = min(wide - 1, math.floor(x0)), min(high - 1, math.floor(y0))
                image = image.crop(
                    (left, top, max(left + 1, math.ceil(x1)), max(top + 1, math.ceil(y1)))
                )
            return DecodedImage(_to_rgb(image), header)
    except _DECODER_ERRORS as error:
        raise CorruptImageError(
            f"the {header.format} cannot be decoded ({type(error).__name__})"
        ) from error
