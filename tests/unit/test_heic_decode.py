"""HEIC photographs: recognised, measured from their boxes, and decoded by the pinned FFmpeg.

The fixtures in `tests/fixtures/heic/` are made up (`scripts/make_heic_fixtures.py`): a colour
gradient with two shapes, stored as a phone stores a photograph (a grid of HEVC tiles, a thumbnail
and a rotation property) or as one plain image. The tests that decode need the pinned FFmpeg, as
the video tests do.
"""

import struct
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from backend.infrastructure.media.heic import HeicConverter, ffmpeg_converter, stored_size
from backend.infrastructure.media.image import (
    CorruptImageError,
    ImageError,
    ImageTooLargeError,
    UnsupportedImageError,
    decode_image,
    read_header,
)
from backend.infrastructure.media.video import MediaTools, MediaToolsMissingError
from tests.fixtures.media import installed_tools

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "heic"
WIDTH, HEIGHT = 100, 76
LIMIT = 10**6


def fixture(name: str) -> bytes:
    return (FIXTURES / f"{name}.heic").read_bytes()


def expected() -> NDArray[np.int_]:
    """The picture the fixtures were made from (`picture()` in the script), before HEVC."""
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    shades = np.stack([x * 255 // WIDTH, y * 255 // HEIGHT, (x + y) * 255 // (WIDTH + HEIGHT)], -1)
    from PIL import Image, ImageDraw

    image = Image.fromarray(shades.astype("uint8"))
    draw = ImageDraw.Draw(image)
    draw.ellipse((10, 8, 35, 28), fill=(250, 220, 180))
    draw.rectangle((75, 52, 95, 70), fill=(10, 10, 10))
    return np.asarray(image).astype(int)


@pytest.fixture(scope="module")
def heic() -> HeicConverter:
    return ffmpeg_converter(installed_tools)


def decoded(name: str, heic: HeicConverter, **options: Any) -> NDArray[np.int_]:
    return decode_image(fixture(name), max_pixels=LIMIT, heic=heic, **options).pixels.astype(int)


def close(found: NDArray[np.int_], wanted: NDArray[np.int_]) -> None:
    """HEVC is lossy, and the shapes' edges move a little; a wrong turn or flip is far off."""
    assert found.shape == wanted.shape
    assert np.abs(found - wanted).mean() < 3


# --- the header: read from the boxes, nothing decoded ----------------------------------


@pytest.mark.parametrize(
    ("name", "size"),
    [("single", (WIDTH, HEIGHT)), ("single_exif6", (WIDTH, HEIGHT)), ("grid", (WIDTH, HEIGHT))]
    # (the size as stored: the rotation is not applied to it, as an image's orientation is not)
    + [("grid_irot1", (WIDTH, HEIGHT)), ("grid_irot3_imir0", (WIDTH, HEIGHT))],
)
def test_the_header_gives_the_stored_size_without_decoding(
    name: str, size: tuple[int, int]
) -> None:
    header = read_header(fixture(name))

    assert (header.format, header.mime_type) == ("HEIC", "image/heic")
    assert (header.width, header.height) == size


def test_a_heic_is_recognised_by_its_brand_not_its_name() -> None:
    data = bytearray(fixture("single"))
    assert data[4:8] == b"ftyp"
    data[8:12] = b"heix"  # another HEVC brand as the major brand
    assert read_header(bytes(data)).format == "HEIC"


def test_a_heif_without_a_codec_brand_is_still_not_ours() -> None:
    data = bytearray(fixture("single"))
    data[8:12] = b"mif1"  # the brand list ends `mif1heic`: cut the `heic` away
    data[20:28] = b"mif1mif1"
    with pytest.raises(UnsupportedImageError):
        read_header(bytes(data))


# --- decoding ----------------------------------


def test_an_ordinary_heic_decodes_to_rgb(heic: HeicConverter) -> None:
    image = decode_image(fixture("single"), max_pixels=LIMIT, heic=heic)

    assert image.pixels.dtype == np.uint8
    assert (image.header.format, image.header.mime_type) == ("HEIC", "image/heic")
    assert not image.pixels.flags.writeable
    close(image.pixels.astype(int), expected())


def test_a_phone_style_grid_with_a_thumbnail_decodes_as_the_big_picture(
    heic: HeicConverter,
) -> None:
    """Twelve tiles joined, cut back to the photograph's size; the thumbnail is not the answer."""
    close(decoded("grid", heic), expected())


def test_the_rotation_property_is_applied_once(heic: HeicConverter) -> None:
    close(decoded("grid_irot1", heic), np.rot90(expected(), 1))  # (a quarter turn anticlockwise)
    close(decoded("grid_irot3_imir0", heic), np.flipud(np.rot90(expected(), 3)))


def test_the_exif_orientation_of_a_heic_is_not_applied_on_top(heic: HeicConverter) -> None:
    """The HEIF standard gives the orientation as `irot` and `imir` only; a file that has an EXIF
    orientation and none of those is shown as stored, as every HEIF reader shows it."""
    close(decoded("single_exif6", heic), expected())


def test_a_part_of_the_upright_picture_can_be_kept(heic: HeicConverter) -> None:
    whole = expected()
    upright = np.rot90(whole, 1)

    part = decoded("grid_irot1", heic, part=(0.0, 0.0, 0.5, 0.5))

    close(part, upright[: upright.shape[0] // 2, : upright.shape[1] // 2])


# --- what is refused, and before what ----------------------------------


def test_a_heic_without_a_decoder_is_refused_like_any_other_format_that_is_not_ours() -> None:
    with pytest.raises(UnsupportedImageError):
        decode_image(fixture("single"), max_pixels=LIMIT)


def test_too_many_pixels_are_refused_from_the_header_before_ffmpeg_starts() -> None:
    def never(_data: bytes, _max_pixels: int) -> bytes:
        raise AssertionError("FFmpeg was asked to decode a picture that is too large")

    with pytest.raises(ImageTooLargeError):
        decode_image(fixture("grid"), max_pixels=WIDTH * HEIGHT - 1, heic=never)


def test_a_picture_larger_than_its_header_says_is_stopped_when_it_outgrows_the_limit(
    heic: HeicConverter,
) -> None:
    data = bytearray(fixture("single"))
    at = data.index(b"ispe") + 8  # the primary image's size: make it claim 10 by 10
    assert struct.unpack(">II", data[at : at + 8]) == (WIDTH, HEIGHT)
    data[at : at + 8] = struct.pack(">II", 10, 10)

    with pytest.raises(ImageTooLargeError):
        decode_image(bytes(data), max_pixels=1000, heic=heic)


def test_the_size_check_is_made_on_the_size_the_file_gives() -> None:
    data = bytearray(fixture("single"))
    at = data.index(b"ispe") + 8
    data[at : at + 8] = struct.pack(">II", 10_000, 10_000)

    with pytest.raises(ImageTooLargeError):
        decode_image(bytes(data), max_pixels=LIMIT, heic=lambda *_: b"")


@pytest.mark.parametrize("name", ["single", "grid", "grid_irot1"])
def test_pixels_that_are_cut_off_or_spoiled_are_corrupt(name: str, heic: HeicConverter) -> None:
    whole = fixture(name)
    start = whole.index(b"mdat") + 4
    for damaged in (whole[: start + 40], whole[:start] + bytes(len(whole) - start)):
        with pytest.raises(CorruptImageError):
            decode_image(damaged, max_pixels=LIMIT, heic=heic)


def test_a_header_that_is_cut_short_or_spoiled_is_corrupt_and_nothing_else(
    heic: HeicConverter,
) -> None:
    whole = fixture("grid")
    for length in range(0, 700, 7):  # (every cut through the boxes that describe the picture)
        try:
            decode_image(whole[:length], max_pixels=LIMIT, heic=heic)
        except ImageError:
            pass  # (refused: unsupported while there is no brand yet, corrupt after it)
        else:
            raise AssertionError(f"{length} bytes were accepted")


def test_no_spoiled_header_fails_any_way_but_as_a_corrupt_or_unsupported_image() -> None:
    whole = bytearray(fixture("grid"))
    rng = np.random.default_rng(3)
    for _ in range(400):
        spoiled = bytearray(whole)
        for at in rng.integers(0, 600, 4):
            spoiled[at] = int(rng.integers(0, 256))
        try:
            read_header(bytes(spoiled))
        except ImageError:
            pass


def test_the_box_reader_does_not_follow_a_size_past_its_container() -> None:
    data = bytearray(fixture("single"))
    meta = data.index(b"meta") - 4
    data[meta : meta + 4] = struct.pack(">I", len(data) * 2)  # a meta box bigger than the file
    with pytest.raises(CorruptImageError):
        read_header(bytes(data))
    with pytest.raises(ValueError, match="larger"):
        stored_size(bytes(data))


# --- the FFmpeg run ----------------------------------


def test_nothing_of_the_picture_is_left_in_the_temporary_folder(
    heic: HeicConverter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    decoded("grid", heic)

    assert list(tmp_path.iterdir()) == []


def test_an_ffmpeg_that_cannot_start_is_a_missing_tool_not_a_corrupt_picture(
    tmp_path: Path,
) -> None:
    tools = MediaTools(tmp_path / "no-such-ffmpeg.exe", tmp_path / "no-such-ffprobe.exe")

    with pytest.raises(MediaToolsMissingError):
        decode_image(fixture("single"), max_pixels=LIMIT, heic=ffmpeg_converter(lambda: tools))


def test_the_tools_are_looked_for_only_when_a_heic_needs_them() -> None:
    def missing() -> MediaTools:
        raise MediaToolsMissingError("absent")

    convert = ffmpeg_converter(missing)
    with pytest.raises(MediaToolsMissingError):
        decode_image(fixture("single"), max_pixels=LIMIT, heic=convert)
    # (a picture of another kind never asks)
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (8, 8)).save(out, "PNG")
    assert decode_image(out.getvalue(), max_pixels=LIMIT, heic=convert).width == 8


# --- a review's findings ------------------------------------------------------------------------


def _box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 8 + len(body)) + kind + body


_FTYP = _box(b"ftyp", b"heic\0\0\0\0mif1heic")
_EMPTY_IPRP = _box(b"iprp", _box(b"ipco", b"") + _box(b"ipma", bytes(8)))


@pytest.mark.parametrize(
    "boxes",
    [
        # (a box that ends the file before the fields it must hold)
        _box(b"meta", bytes(4) + _EMPTY_IPRP + _box(b"pitm", b"")),
        _box(b"meta", bytes(4) + _EMPTY_IPRP + _box(b"pitm", b"\0")),
        _box(
            b"meta",
            bytes(4)
            + _box(b"pitm", bytes(6))
            + _box(b"iprp", _box(b"ipco", b"") + _box(b"ipma", b"\0\0")),
        ),
    ],
    ids=["empty pitm", "pitm cut at its version", "ipma cut short"],
)
def test_boxes_that_end_the_file_early_are_corrupt_not_a_crash(boxes: bytes) -> None:
    with pytest.raises(CorruptImageError):
        read_header(_FTYP + boxes)


def test_an_image_sequence_is_not_a_photograph() -> None:
    """`hevc` names an image sequence, which has no primary picture to show."""
    data = bytearray(fixture("single"))
    data[8:12] = b"hevc"
    data[20:28] = b"mif1mif1"
    with pytest.raises(UnsupportedImageError):
        read_header(bytes(data))
