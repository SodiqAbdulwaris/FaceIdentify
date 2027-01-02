"""Make the synthetic HEIC fixtures in `tests/fixtures/heic/` (they are committed; this is how).

A phone stores a photograph as a grid of HEVC tiles with a thumbnail beside it, and gives its
rotation as an `irot` property. Those are the files FaceIdentify must read, and no encoder that the
project ships can make them, so this script encodes the tiles with `pillow-heif` and writes the
container by hand. `pillow-heif` is not a dependency of the project (its Windows wheels contain GPL
code, `docs/research/licensing-and-commercialization.md`): use it in a scratch environment, once:

    uv run --no-project --with pillow-heif --with numpy python scripts/make_heic_fixtures.py

Nothing here is a real photograph: the picture is a colour gradient with two shapes, made up.
"""

import io
import struct
import sys
from pathlib import Path

import numpy as np
import pillow_heif
from PIL import Image, ImageDraw

pillow_heif.register_heif_opener()

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "heic"
WIDTH, HEIGHT, TILE = 100, 76, 64  # (small: the API tests allow 10,000 pixels)


def picture() -> Image.Image:
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    shades = np.stack([x * 255 // WIDTH, y * 255 // HEIGHT, (x + y) * 255 // (WIDTH + HEIGHT)], -1)
    image = Image.fromarray(shades.astype("uint8"))
    draw = ImageDraw.Draw(image)
    draw.ellipse((10, 8, 35, 28), fill=(250, 220, 180))
    draw.rectangle((75, 52, 95, 70), fill=(10, 10, 10))
    return image


def box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(body), kind) + body


def full(kind: bytes, version: int, flags: int, body: bytes) -> bytes:
    return box(kind, struct.pack(">I", (version << 24) | flags) + body)


def boxes(data: bytes, start: int, end: int) -> list[tuple[bytes, int, int]]:
    found, at = [], start
    while at < end:
        size, kind = struct.unpack(">I4s", data[at : at + 8])
        found.append((kind, at + 8, at + size))
        at += size
    return found


def encoded_tile(image: Image.Image) -> tuple[bytes, bytes, bytes]:
    """The `hvcC` box, the `colr` box and the HEVC data of a picture saved as a one-image HEIC."""
    out = io.BytesIO()
    image.save(out, "HEIF", quality=92)
    heic = out.getvalue()
    top = {kind: (a, b) for kind, a, b in boxes(heic, 0, len(heic))}
    meta = {kind: (a, b) for kind, a, b in boxes(heic, top[b"meta"][0] + 4, top[b"meta"][1])}
    ipco = {kind: (a, b) for kind, a, b in boxes(heic, *meta[b"iprp"])}[b"ipco"]
    properties = {kind: heic[a - 8 : b] for kind, a, b in boxes(heic, *ipco)}
    at = meta[b"iloc"][0]
    sizes, base_size = heic[at + 4], heic[at + 5] >> 4
    at += 8 + 2 + (2 if heic[at] in (1, 2) else 0) + 2
    base = int.from_bytes(heic[at : at + base_size], "big")
    at += base_size + 2
    offset = base + int.from_bytes(heic[at : at + (sizes >> 4)], "big")
    length = int.from_bytes(heic[at + (sizes >> 4) : at + (sizes >> 4) + (sizes & 15)], "big")
    return properties[b"hvcC"], properties.get(b"colr", b""), heic[offset : offset + length]


def grid(rotation: int | None = None, mirror: int | None = None) -> bytes:
    """A HEIF tile grid of the picture and a thumbnail, turned by `irot` and mirrored by `imir`."""
    image = picture()
    columns, rows = -(-WIDTH // TILE), -(-HEIGHT // TILE)
    canvas = Image.new("RGB", (columns * TILE, rows * TILE))
    canvas.paste(image)
    tiles = [
        encoded_tile(canvas.crop((c * TILE, r * TILE, (c + 1) * TILE, (r + 1) * TILE)))
        for r in range(rows)
        for c in range(columns)
    ]
    thumbnail = encoded_tile(image.resize((40, 30)))
    count = len(tiles)
    grid_id, thumbnail_id = count + 1, count + 2
    # (version 0, 16-bit sizes, then the rows and columns less one, and the picture's own size)
    items = [t[2] for t in tiles] + [
        struct.pack(">BBBBHH", 0, 0, rows - 1, columns - 1, WIDTH, HEIGHT)
    ]
    items.append(thumbnail[2])
    properties = [
        tiles[0][0],  # 1: the tiles' codec configuration
        full(b"ispe", 0, 0, struct.pack(">II", TILE, TILE)),  # 2
        full(b"ispe", 0, 0, struct.pack(">II", WIDTH, HEIGHT)),  # 3: the picture, before rotation
        tiles[0][1],  # 4: colour
        thumbnail[0],  # 5
        full(b"ispe", 0, 0, struct.pack(">II", 40, 30)),  # 6
    ]
    on_grid = [3]
    for kind, value in ((b"irot", rotation), (b"imir", mirror)):
        if value is not None:
            properties.append(box(kind, bytes([value])))
            on_grid.append(0x80 | len(properties))  # (essential)
    hidden = lambda item, kind: full(  # noqa: E731
        b"infe", 2, 1, struct.pack(">HH4s", item, 0, kind) + b"\0"
    )
    infe = b"".join(hidden(i + 1, b"hvc1") for i in range(count))
    infe += full(b"infe", 2, 0, struct.pack(">HH4s", grid_id, 0, b"grid") + b"\0")
    infe += hidden(thumbnail_id, b"hvc1")
    association = struct.pack(">I", count + 2)
    for i in range(count):
        association += struct.pack(">HB", i + 1, 3) + bytes([0x81, 0x02, 0x84])
    association += struct.pack(">HB", grid_id, len(on_grid)) + bytes(on_grid)
    association += struct.pack(">HB", thumbnail_id, 2) + bytes([0x85, 0x06])
    references = box(
        b"dimg",
        struct.pack(">HH", grid_id, count)
        + b"".join(struct.pack(">H", i + 1) for i in range(count)),
    ) + box(b"thmb", struct.pack(">HHH", thumbnail_id, 1, grid_id))

    def meta(data_start: int) -> bytes:
        places, at = struct.pack(">BBH", 0x44, 0, len(items)), data_start + 8
        for number, data in enumerate(items, 1):
            places += struct.pack(">HHHII", number, 0, 1, at, len(data))
            at += len(data)
        return full(
            b"meta",
            0,
            0,
            full(b"hdlr", 0, 0, struct.pack(">I4s12x", 0, b"pict") + b"\0")
            + full(b"pitm", 0, 0, struct.pack(">H", grid_id))
            + full(b"iloc", 0, 0, places)
            + full(b"iinf", 0, 0, struct.pack(">H", len(items)) + infe)
            + full(b"iref", 0, 0, references)
            + box(b"iprp", box(b"ipco", b"".join(properties)) + full(b"ipma", 0, 0, association)),
        )

    header = box(b"ftyp", b"heic" + struct.pack(">I", 0) + b"mif1heic")
    return header + meta(len(header) + len(meta(0))) + box(b"mdat", b"".join(items))


def single(exif_orientation: int | None = None) -> bytes:
    """An ordinary one-image HEIC, maybe with an EXIF orientation (which HEIF says to ignore)."""
    out = io.BytesIO()
    options = {}
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        options["exif"] = exif
    picture().save(out, "HEIF", quality=92, **options)
    return out.getvalue()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "single.heic": single(),
        "single_exif6.heic": single(exif_orientation=6),
        "grid.heic": grid(),
        "grid_irot1.heic": grid(rotation=1),  # a quarter turn anticlockwise
        "grid_irot3_imir0.heic": grid(rotation=3, mirror=0),
    }
    for name, data in files.items():
        (OUT / name).write_bytes(data)
        print(f"{name}: {len(data)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
