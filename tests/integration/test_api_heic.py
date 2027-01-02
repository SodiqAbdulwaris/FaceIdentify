"""HEIC photographs through the API: imported, processed, searched with, and shown as JPEG.

The window cannot show a HEIC, so every picture the API gives for one (the full-size view, the
preview in a list, a face's crop) is a JPEG, while the original stays exactly what was imported and
what an export copies. The pictures are made up (`scripts/make_heic_fixtures.py`).
"""

import io
import shutil
import struct
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend.api.routes import sources as source_routes
from backend.app.runtime.perception_client import Detected
from backend.infrastructure.media.video import MediaTools, MediaToolsMissingError
from backend.ml.contracts.messages import Detection
from tests.fixtures.api import Api, error, imported
from tests.integration.test_api_face_search import FACE_SEARCH, SOURCES, snapshot
from tests.integration.test_api_memory import index_caught_up
from tests.integration.test_api_processing_routes import finished, process
from tests.integration.test_api_search import FACES, name_identity

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "heic"


def photo(api: Api, fixture: str = "grid_irot1", name: str = "ada.heic") -> Path:
    path = api.folder / name
    shutil.copyfile(FIXTURES / f"{fixture}.heic", path)
    return path


def jpeg_size(response_body: bytes) -> tuple[int, int]:
    assert response_body[:2] == b"\xff\xd8"
    return Image.open(io.BytesIO(response_body)).size


async def test_a_heic_is_imported_processed_searched_with_and_shown_as_jpeg(
    processing_api: Api, tmp_path: Path
) -> None:
    api = processing_api
    assert api.perception is not None
    api.perception.vector = FACES[0]
    path = photo(api)
    original = path.read_bytes()
    source = await imported(api, path=str(path), display_name="Ada")
    await finished(api, (await process(api, source))["id"])
    await index_caught_up(api)
    await name_identity(api, source, "Ada")

    by_path = await api.client.post(FACE_SEARCH, json={"path": str(path)})
    by_bytes = await api.client.post(
        FACE_SEARCH, content=original, headers={"content-type": "image/heic"}
    )
    full = await api.client.get(source["original"]["url"])
    preview = await api.client.get(f"{SOURCES}/{source['id']}/preview")
    out = tmp_path / "out"
    out.mkdir()
    exported = await api.client.post(f"{SOURCES}/{source['id']}/export", json={"folder": str(out)})

    assert source["mime_type"] == "image/heic"
    # (stored 100 by 76 and turned a quarter: the Source records it as it is shown)
    assert (source["width"], source["height"]) == (76, 100)
    assert by_path.status_code == by_bytes.status_code == 200
    assert by_path.json() == by_bytes.json()
    [only] = by_path.json()["faces"]
    assert only["possible_people"][0]["identity"]["person"]["display_name"] == "Ada"
    assert full.headers["content-type"] == "image/jpeg"
    assert jpeg_size(full.content) == (76, 100)  # upright: the rotation applied once
    assert preview.headers["content-type"] == "image/jpeg"
    assert jpeg_size(preview.content) == (76, 100)
    assert exported.status_code == 200, exported.text
    assert (out / "ada.heic").read_bytes() == original  # the original bytes, not the JPEG
    assert path.read_bytes() == original


async def test_the_full_size_view_is_a_jpeg_of_the_upright_photograph(processing_api: Api) -> None:
    api = processing_api
    source = await imported(api, path=str(photo(api, "grid_irot3_imir0")))

    full = await api.client.get(source["original"]["url"])
    again = await api.client.get(
        source["original"]["url"], headers={"If-None-Match": full.headers["etag"]}
    )

    pixels = np.asarray(Image.open(io.BytesIO(full.content)).convert("RGB"))
    assert pixels.shape == (100, 76, 3)
    assert again.status_code == 304


async def test_a_face_of_a_heic_can_be_cut_out(processing_api: Api) -> None:
    api = processing_api
    assert api.perception is not None
    detector = api.perception.detector
    api.perception.detect = lambda _pixels: Detected(  # type: ignore[method-assign, assignment]
        (Detection(0, 0, (0.1, 0.2, 0.5, 0.9), 0.9, None),), detector
    )
    source = await imported(api, path=str(photo(api)))
    await finished(api, (await process(api, source))["id"])

    occurrences = (await api.client.get(f"{SOURCES}/{source['id']}/occurrences")).json()
    [occurrence] = occurrences["items"]
    crop = await api.client.get(occurrence["representative_observation"]["face_crop"]["url"])

    assert crop.status_code == 200, crop.text
    assert crop.headers["content-type"] == "image/jpeg"
    assert jpeg_size(crop.content)[0] > 0


async def test_a_damaged_heic_is_refused_as_corrupt_everywhere(processing_api: Api) -> None:
    api = processing_api
    data = bytearray((FIXTURES / "grid.heic").read_bytes())
    start = data.index(b"mdat") + 4
    data[start:] = bytes(len(data) - start)  # the header is fine, the pixels are not
    damaged = api.folder / "damaged.heic"
    damaged.write_bytes(bytes(data))
    cut = api.folder / "cut.heic"
    cut.write_bytes(bytes(data[: data.index(b"meta") + 30]))
    before = snapshot(api)

    for path in (damaged, cut):
        error(await api.client.post(FACE_SEARCH, json={"path": str(path)}), 422, "MEDIA_CORRUPT")
        error(
            await api.client.post(f"{SOURCES}/import", json={"path": str(path)}),
            422,
            "MEDIA_CORRUPT",
        )
    error(
        await api.client.post(
            FACE_SEARCH, content=bytes(data), headers={"content-type": "image/heic"}
        ),
        422,
        "MEDIA_CORRUPT",
    )

    assert snapshot(api) == before


async def test_a_heic_with_too_many_pixels_is_refused_from_its_header(processing_api: Api) -> None:
    api = processing_api
    data = bytearray((FIXTURES / "single.heic").read_bytes())
    at = data.index(b"ispe") + 8
    data[at : at + 8] = struct.pack(">II", 20_000, 20_000)  # 400 million pixels
    huge = api.folder / "huge.heic"
    huge.write_bytes(bytes(data))
    before = snapshot(api)

    error(
        await api.client.post(f"{SOURCES}/import", json={"path": str(huge)}), 413, "MEDIA_TOO_LARGE"
    )
    error(await api.client.post(FACE_SEARCH, json={"path": str(huge)}), 413, "MEDIA_TOO_LARGE")

    assert snapshot(api) == before


async def test_without_ffmpeg_a_heic_is_unavailable_not_broken(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    source = await imported(api, path=str(photo(api)))
    full = await api.client.get(source["original"]["url"])
    etag = full.headers["etag"]

    def missing(_root: Path) -> MediaTools:
        raise MediaToolsMissingError("absent")

    monkeypatch.setattr(source_routes, "media_tools", missing)
    other = photo(api, "single", "other.heic")

    error(
        await api.client.post(f"{SOURCES}/import", json={"path": str(other)}),
        503,
        "MEDIA_TOOLS_UNAVAILABLE",
    )
    error(
        await api.client.post(FACE_SEARCH, json={"path": str(other)}),
        503,
        "MEDIA_TOOLS_UNAVAILABLE",
    )
    error(await api.client.get(f"{SOURCES}/{source['id']}/preview"), 503, "MEDIA_TOOLS_UNAVAILABLE")
    error(await api.client.get(source["original"]["url"]), 503, "MEDIA_TOOLS_UNAVAILABLE")
    # (a picture the browser already has is not decoded again to say so)
    again = await api.client.get(source["original"]["url"], headers={"If-None-Match": etag})
    assert again.status_code == 304
