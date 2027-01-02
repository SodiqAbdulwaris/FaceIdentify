"""Face search through the API (M5 step 5b; TST-056; API section 12.2).

A picture goes in, the people it may show come out, and nothing is remembered: no row, no file, no
job. Perception is planted (no weights); the library, the index and the recognition policy are real.
"""

import asyncio
import hashlib
import os
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import anyio
import pytest
from sqlalchemy import select
from sqlalchemy.orm import class_mapper

from backend.api.startup import ProcessingUnavailableError
from backend.app.identities.models import Evidence, Identity
from backend.app.jobs.models import Job
from backend.app.memory.models import Observation, Occurrence, Representation
from backend.app.processing.models import ProcessingRun
from backend.app.runtime.perception_client import (
    Detected,
    FaceVector,
    PerceptionError,
    Represented,
)
from backend.app.sources.models import Artifact, Source
from backend.infrastructure.indexing.representation_index import IndexUnusableError
from backend.infrastructure.storage import local_path
from backend.ml.contracts.messages import Detection
from backend.ml.contracts.protocol import ContractError, MLErrorCode
from backend.ml.supervisor.lease import is_interactive
from backend.ml.supervisor.supervisor import MLUnavailableError
from tests.fixtures.api import Api, error, imported, processing_app
from tests.fixtures.links import link_directory
from tests.integration.test_api_memory import index_caught_up, processed
from tests.integration.test_api_processing_routes import finished, process
from tests.integration.test_api_search import FACES, face, name_identity

FACE_SEARCH = "/api/v1/search/face"
SOURCES = "/api/v1/sources"
PEOPLE = "/api/v1/people"

MODELS = (
    Source,
    Artifact,
    Observation,
    Representation,
    Occurrence,
    Identity,
    Evidence,
    Job,
    ProcessingRun,
)


def snapshot(api: Api) -> dict[str, Any]:
    """Everything a query could have written: the full contents of every authoritative table and
    the hash of every file in the library (a same-size overwrite or an update shows)."""
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        rows = {
            model.__tablename__: sorted(
                repr({c.key: getattr(row, c.key) for c in class_mapper(model).column_attrs})
                for row in session.scalars(select(model))
            )
            for model in MODELS
        }
    files = {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for root in (api.backend.settings.library_root, api.backend.settings.local_state_root)
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.name.endswith((".db-wal", ".db-shm", ".lock"))
    }
    return {"rows": rows, "files": files}


async def look(api: Api, vector: Any, name: str = "query.png") -> dict[str, Any]:
    """Search with the picture `name`, which the planted perception sees as `vector`."""
    assert api.perception is not None
    api.perception.vector = vector
    response = await api.client.post(FACE_SEARCH, json={"path": str(api.image(name))})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_a_known_face_finds_its_person_and_shows_the_similarity(processing_api: Api) -> None:
    api = processing_api
    ada = await name_identity(api, await face(api, "ada.png", 0), "Ada")
    await name_identity(api, await face(api, "bob.png", 1), "Bob")

    found = await look(api, FACES[0])

    [only] = found["faces"]
    assert only["index"] == 0
    assert 0 < only["bounding_box"]["width"] <= 1
    names = [p["identity"]["person"]["display_name"] for p in only["possible_people"]]
    assert names[0] == "Ada"  # the nearest first
    assert only["possible_people"][0]["similarity"] > 0.99
    assert only["possible_people"][0]["identity"]["person"]["id"] == ada["id"]
    assert only["retrieval_complete"] is True
    assert only["status"] in {"IDENTITY_ANSWER", "POSSIBLE_PEOPLE"}
    assert found["ranking"]["plan"] == "FACE_QUERY"
    assert (
        found["ranking"]["similarity"] == "COSINE_UNCALIBRATED"
    )  # a similarity, not a probability


async def test_a_face_nobody_resembles_is_not_given_a_name(processing_api: Api) -> None:
    api = processing_api
    await name_identity(api, await face(api, "ada.png", 0), "Ada")

    found = await look(api, FACES[3])

    [only] = found["faces"]
    assert only["status"] != "IDENTITY_ANSWER"
    assert only["identity_answer"] is None
    assert all(p["similarity"] < 0.5 for p in only["possible_people"])


async def test_a_picture_with_no_face_answers_with_nothing(processing_api: Api) -> None:
    api = processing_api
    assert api.perception is not None
    detector = api.perception.detector
    api.perception.detect = lambda pixels: Detected((), detector)  # type: ignore[method-assign]

    response = await api.client.post(FACE_SEARCH, json={"path": str(api.image("empty.png"))})

    assert response.status_code == 200
    assert response.json()["faces"] == []


async def test_a_search_writes_nothing_and_repeating_it_changes_nothing(
    processing_api: Api,
) -> None:
    api = processing_api
    await name_identity(api, await face(api, "ada.png", 0), "Ada")
    before = snapshot(api)

    first = await look(api, FACES[0])
    second = await look(api, FACES[0])
    await look(api, FACES[2])  # a stranger too
    raw = await api.client.post(
        FACE_SEARCH,
        content=api.image("again.png").read_bytes(),
        headers={"content-type": "image/png"},
    )

    assert first == second
    assert raw.status_code == 200
    assert snapshot(api) == before  # no Source, Observation, Identity, Evidence, job, run or file


async def test_concurrent_opt_in_and_default_searches_keep_crops_separate(
    processing_api: Api,
) -> None:
    api = processing_api
    path = api.image("parallel.png", size=(80, 60))
    opted, default = await asyncio.gather(
        api.client.post(FACE_SEARCH + "?include_crops=true", json={"path": str(path)}),
        api.client.post(FACE_SEARCH, json={"path": str(path)}),
    )
    assert opted.status_code == 200
    assert default.status_code == 200
    assert opted.json()["crops"][0]["status"] == "available"
    assert "crops" not in default.json()


async def test_crop_uses_detector_pixels_and_is_not_logged(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    import numpy as np
    from PIL import Image

    from backend.api.routes import face_search
    from backend.app.recognition import face_query
    from backend.app.recognition.search_crops import search_crops
    from backend.infrastructure.media.image import decode_image

    api = processing_api
    caplog.set_level(logging.DEBUG)
    assert api.perception is not None
    path = api.folder / "oriented.jpg"
    image = Image.new("RGB", (80, 40), "red")
    exif = Image.Exif()
    exif[274] = 6
    image.save(path, exif=exif)
    seen: dict[str, Any] = {"decodes": 0}
    detect = api.perception.detect
    crop = search_crops

    def decode_once(data: bytes, *, max_pixels: int) -> Any:
        seen["decodes"] += 1
        return decode_image(data, max_pixels=max_pixels)

    def detect_pixels(pixels: Any) -> Any:
        seen["detect"] = pixels.copy()
        return detect(pixels)

    def crop_pixels(pixels: Any, faces: Any) -> Any:
        seen["crop"] = pixels.copy()
        return crop(pixels, faces)

    monkeypatch.setattr(face_query, "decode_image", decode_once)
    monkeypatch.setattr(api.perception, "detect", detect_pixels)
    monkeypatch.setattr(face_search, "search_crops", crop_pixels)
    response = await api.client.post(FACE_SEARCH + "?include_crops=true", json={"path": str(path)})
    assert response.status_code == 200
    assert seen["decodes"] == 1
    assert seen["detect"].shape[:2] == (80, 40)
    assert np.array_equal(seen["detect"], seen["crop"])
    assert response.json()["crops"][0]["data_base64"][:64] not in caplog.text


async def test_search_crops_are_opt_in_and_leave_library_unchanged(processing_api: Api) -> None:
    api = processing_api
    image = api.image("preview.png", size=(80, 60))
    before = snapshot(api)
    without = await api.client.post(FACE_SEARCH, json={"path": str(image)})
    with_crops = await api.client.post(
        FACE_SEARCH + "?include_crops=true", json={"path": str(image)}
    )
    assert without.status_code == with_crops.status_code == 200
    assert "crops" not in without.json()
    assert with_crops.headers["cache-control"] == "no-store"
    assert with_crops.json()["crops"][0]["status"] == "available"
    assert with_crops.json()["crops"][0]["index"] == with_crops.json()["faces"][0]["index"]
    assert snapshot(api) == before


async def test_a_face_search_asks_the_worker_as_interactive_and_processing_does_not(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #175: a face search is served before background processing at the worker's next safe
    boundary, so its perception must be marked interactive, and processing's must not be."""
    api = processing_api
    assert api.perception is not None
    marks: list[tuple[str, bool]] = []
    for stage in ("detect", "represent"):
        real = getattr(api.perception, stage)

        def spy(*args: Any, _real: Any = real, _stage: str = stage, **kwargs: Any) -> Any:
            marks.append((_stage, is_interactive()))
            return _real(*args, **kwargs)

        monkeypatch.setattr(api.perception, stage, spy)
    api.perception.vector = FACES[0]
    await processed(api, "p.png")
    processing = list(marks)
    marks.clear()

    searched = await api.client.post(FACE_SEARCH, json={"path": str(api.image("q.png"))})

    assert searched.status_code == 200, searched.text
    assert processing == [("detect", False), ("represent", False)]
    assert marks == [("detect", True), ("represent", True)]


async def test_opening_search_gets_recognition_ready_once_and_keeps_nothing(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    assert api.perception is not None
    assert api.backend.library is not None
    asked: list[tuple[str, bool]] = []

    def spy(stage: str, real: Any) -> Any:
        def call(*args: Any) -> Any:
            asked.append((stage, is_interactive()))
            if stage != "index":
                assert not args[0].any()  # nobody's picture
            return real(*args)

        return call

    for stage in ("detect", "represent"):
        monkeypatch.setattr(api.perception, stage, spy(stage, getattr(api.perception, stage)))
    coordinator = api.backend.library.coordinator
    monkeypatch.setattr(
        coordinator, "open_for_recognition", spy("index", coordinator.open_for_recognition)
    )
    before = snapshot(api)

    answers = [await api.client.post(f"{FACE_SEARCH}/warm") for _ in range(3)]

    assert [(a.status_code, a.content) for a in answers] == [(204, b"")] * 3
    assert asked == [("detect", True), ("represent", True), ("index", False)]
    assert snapshot(api) == before


async def test_a_worker_that_cannot_start_is_tried_once_and_left_for_the_search_to_explain(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    tried: list[int] = []

    def broken(_pixels: Any) -> Any:
        tried.append(1)
        raise PerceptionError(MLErrorCode.INFERENCE_FAILED, "the worker is gone")

    monkeypatch.setattr(processing_api.perception, "detect", broken)

    for _ in range(2):
        assert (await processing_api.client.post(f"{FACE_SEARCH}/warm")).status_code == 204
    assert tried == [1]


async def test_search_gets_ready_later_when_the_models_were_not_there_yet(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    assert api.perception is not None
    assert api.backend.processing is not None

    def no_configuration(_session: Any) -> Any:
        raise ProcessingUnavailableError("nothing is configured")

    settings = api.backend.processing
    monkeypatch.setattr(api.backend, "processing", replace(settings, request_for=no_configuration))
    assert (await api.client.post(f"{FACE_SEARCH}/warm")).status_code == 204
    monkeypatch.setattr(api.backend, "processing", settings)
    looked: list[Any] = []

    def spy(pixels: Any, _real: Any = api.perception.detect) -> Any:
        looked.append(pixels)
        return _real(pixels)

    monkeypatch.setattr(api.perception, "detect", spy)

    await api.client.post(f"{FACE_SEARCH}/warm")

    assert len(looked) == 1


async def test_two_searches_are_both_at_the_worker_boundary_together(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #175: searches are not held back outside the lease queue, where a waiting background
    request could be chosen before them. Each holds at the barrier until the other has arrived, so
    a gate that let only one search in at a time would break the barrier and fail both."""
    api = processing_api
    assert api.perception is not None
    api.perception.vector = FACES[0]
    await processed(api, "p.png")
    both = threading.Barrier(2, timeout=10)
    real = api.perception.detect

    def meet(*args: Any, **kwargs: Any) -> Any:
        both.wait()
        return real(*args, **kwargs)

    monkeypatch.setattr(api.perception, "detect", meet)
    path = str(api.image("q.png"))

    first, second = await asyncio.gather(
        api.client.post(FACE_SEARCH, json={"path": path}),
        api.client.post(FACE_SEARCH, json={"path": path}),
    )

    assert (first.status_code, second.status_code) == (200, 200), (first.text, second.text)


async def test_the_picture_can_be_sent_as_bytes_or_named_by_path(processing_api: Api) -> None:
    api = processing_api
    await name_identity(api, await face(api, "ada.png", 0), "Ada")
    assert api.perception is not None
    api.perception.vector = FACES[0]
    path = api.image("q.png")

    by_path = await api.client.post(FACE_SEARCH, json={"path": str(path)})
    by_bytes = await api.client.post(
        FACE_SEARCH, content=path.read_bytes(), headers={"content-type": "application/octet-stream"}
    )

    assert by_path.status_code == by_bytes.status_code == 200
    assert by_path.json() == by_bytes.json()


async def test_an_avif_is_imported_processed_and_searched_with_like_any_picture(
    processing_api: Api,
) -> None:
    api = processing_api
    assert api.perception is not None
    api.perception.vector = FACES[0]
    picture = api.image("ada.avif", (40, 30), fmt="AVIF")
    source = await imported(api, path=str(picture), display_name="Ada")
    await finished(api, (await process(api, source))["id"])
    await index_caught_up(api)
    await name_identity(api, source, "Ada")

    by_path = await api.client.post(FACE_SEARCH, json={"path": str(picture)})
    by_bytes = await api.client.post(
        FACE_SEARCH, content=picture.read_bytes(), headers={"content-type": "image/avif"}
    )

    assert (source["width"], source["height"]) == (40, 30)
    assert by_path.status_code == by_bytes.status_code == 200
    assert by_path.json() == by_bytes.json()
    [only] = by_path.json()["faces"]
    assert only["possible_people"][0]["identity"]["person"]["display_name"] == "Ada"


async def test_a_damaged_avif_is_refused_as_corrupt_everywhere(processing_api: Api) -> None:
    api = processing_api
    data = bytearray(api.image("whole.avif", (40, 30), fmt="AVIF").read_bytes())
    start = data.index(b"mdat") + 4
    data[start:] = bytes(len(data) - start)  # the header is fine, the pixels are not
    damaged = api.folder / "damaged.avif"
    damaged.write_bytes(bytes(data))
    before = snapshot(api)

    error(await api.client.post(FACE_SEARCH, json={"path": str(damaged)}), 422, "MEDIA_CORRUPT")
    error(
        await api.client.post(
            FACE_SEARCH, content=bytes(data), headers={"content-type": "image/avif"}
        ),
        422,
        "MEDIA_CORRUPT",
    )
    error(
        await api.client.post(f"{SOURCES}/import", json={"path": str(damaged)}),
        422,
        "MEDIA_CORRUPT",
    )

    assert snapshot(api) == before


async def test_a_bad_picture_is_refused_plainly(processing_api: Api, tmp_path: Path) -> None:
    api = processing_api
    note = tmp_path / "note.txt"
    note.write_text("not a picture")

    error(
        await api.client.post(FACE_SEARCH, json={"path": str(tmp_path / "nowhere.png")}),
        400,
        "QUERY_IMAGE_UNREADABLE",
    )
    error(await api.client.post(FACE_SEARCH, json={"nope": 1}), 400, "QUERY_IMAGE_UNREADABLE")
    error(
        await api.client.post(FACE_SEARCH, json={"path": str(note)}),
        415,
        "MEDIA_FORMAT_UNSUPPORTED",
    )
    error(
        await api.client.post(
            FACE_SEARCH, content=b"\x89PNG\r\n\x1a\nbroken", headers={"content-type": "image/png"}
        ),
        422,
        "MEDIA_CORRUPT",
    )
    error(
        await api.client.post(
            FACE_SEARCH, content=b"x" * 100_001, headers={"content-type": "image/png"}
        ),
        413,
        "MEDIA_TOO_LARGE",
    )
    error(
        await api.client.post(
            FACE_SEARCH, json={"path": str(api.image("big.png", size=(200, 200)))}
        ),
        413,
        "MEDIA_TOO_LARGE",
    )


async def test_a_forgotten_face_is_never_offered_and_a_recycled_one_still_is(
    processing_api: Api,
) -> None:
    api = processing_api
    forgotten = await name_identity(api, await face(api, "gone.png", 0), "Ada Forgotten")
    binned = await face(api, "bin.png", 1)
    await name_identity(api, binned, "Bob Recycled")
    deleted = await face(api, "del.png", 2)
    await name_identity(api, deleted, "Cy Deleted")
    await api.client.delete(f"{SOURCES}/{binned['id']}")
    await api.client.delete(f"{SOURCES}/{deleted['id']}")
    assert (await api.client.post(f"{SOURCES}/{deleted['id']}/permanent-delete")).status_code == 204
    assert (await api.client.post(f"{PEOPLE}/{forgotten['id']}/forget")).status_code == 204

    ada = await look(api, FACES[0])
    bob = await look(api, FACES[1])
    cy = await look(api, FACES[2])

    def offered(found: dict[str, Any]) -> list[str]:
        return [
            p["identity"]["person"]["display_name"]
            for f in found["faces"]
            for p in f["possible_people"]
            if p["identity"]["person"]
        ]

    assert "Ada Forgotten" not in offered(ada)  # biometric memory forgotten: not recognisable
    assert offered(bob)[0] == "Bob Recycled"  # the bin keeps recognition memory (section 39)
    assert "Cy Deleted" not in offered(cy)  # its vector went with the image


async def test_when_the_faces_cannot_be_looked_for_the_answer_says_so(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    assert api.perception is not None
    assert api.backend.processing is not None
    path = str(api.image("q.png"))

    def broken(_pixels: Any) -> Any:
        raise PerceptionError(MLErrorCode.INFERENCE_FAILED, "the worker is gone")

    monkeypatch.setattr(api.perception, "detect", broken)
    failed = await api.client.post(FACE_SEARCH, json={"path": path})
    monkeypatch.undo()

    def no_configuration(_session: Any) -> Any:
        raise ProcessingUnavailableError("nothing is configured")

    monkeypatch.setattr(
        api.backend, "processing", replace(api.backend.processing, request_for=no_configuration)
    )
    unavailable = await api.client.post(FACE_SEARCH, json={"path": path})

    assert error(failed, 503, "PERCEPTION_UNAVAILABLE")["retryable"] is True
    error(unavailable, 503, "PROCESSING_UNAVAILABLE")


async def test_face_search_needs_processing_and_a_ready_library(api: Api) -> None:
    error(await api.client.post(FACE_SEARCH, json={"path": "x.png"}), 503, "PROCESSING_UNAVAILABLE")


async def test_an_empty_library_knows_nobody_and_a_poor_detection_says_so(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    assert api.perception is not None
    detector = api.perception.detector

    nobody = await look(api, FACES[0])
    monkeypatch.setattr(
        api.perception,
        "detect",
        lambda _pixels: Detected((Detection(0, 0, (0.2, 0.2, 0.8, 0.8), 0.01, None),), detector),
    )
    poor = await look(api, FACES[0])

    assert nobody["faces"][0]["status"] == "UNKNOWN"
    assert nobody["faces"][0]["possible_people"] == []
    assert poor["faces"][0]["reason"] == "LOW_QUALITY"
    assert poor["faces"][0]["detection_score"] == 0.01


async def test_a_person_seen_twice_counts_both_faces(processing_api: Api) -> None:
    api = processing_api
    await name_identity(api, await face(api, "one.png", 0), "Ada")
    await face(api, "two.png", 0)

    found = await look(api, FACES[0])

    people = found["faces"][0]["possible_people"]
    assert [(p["identity"]["person"]["display_name"], p["matching_faces"]) for p in people] == [
        ("Ada", 2)
    ]


async def test_the_same_search_gives_the_same_answer_after_a_restart(
    tmp_path: Path, clock: Any, new_id: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with processing_app(tmp_path, clock, new_id, monkeypatch) as first:
        await name_identity(first, await face(first, "ada.png", 0), "Ada")
        before = await look(first, FACES[0])
        catalog = first.catalog
    assert catalog is not None

    async with processing_app(
        tmp_path, clock, new_id, monkeypatch, catalog=catalog, folder="after-restart"
    ) as second:
        again = await look(second, FACES[0])
        files = snapshot(second)
        repeat = await look(second, FACES[0])
        unchanged = snapshot(second) == files

    assert again == before  # the memory and its index survived, and the query changed nothing
    assert repeat == again
    assert unchanged


async def test_limits_are_kept_while_the_picture_arrives(
    processing_api: Api, tmp_path: Path
) -> None:
    api = processing_api
    big = tmp_path / "big.bin"
    big.write_bytes(b"x" * 100_001)

    error(await api.client.post(FACE_SEARCH, json={"path": str(big)}), 413, "MEDIA_TOO_LARGE")
    error(await api.client.post(FACE_SEARCH, json={"path": "x" * 9000}), 413, "MEDIA_TOO_LARGE")
    error(
        await api.client.post(FACE_SEARCH, json={"path": "\\server\\share\a.png"}),
        400,
        "QUERY_IMAGE_UNREADABLE",
    )
    error(await api.client.post(FACE_SEARCH, json={"path": 5}), 400, "QUERY_IMAGE_UNREADABLE")
    for network in ("//server/share/a.png", r"/\server/share/a.png", r"\/server/share/a.png"):
        error(
            await api.client.post(FACE_SEARCH, json={"path": network}),
            400,
            "QUERY_PATH_NOT_LOCAL",
        )


async def test_a_path_that_leads_to_a_network_share_through_a_link_is_refused(
    processing_api: Api, tmp_path: Path
) -> None:
    """Issue #174: a link or junction that looks local but points at a share is refused before
    anything is read (the `.invalid` host cannot resolve, so nothing is contacted either way); a
    junction to a local folder is followed as before."""
    api = processing_api
    assert api.perception is not None
    api.perception.vector = FACES[0]
    share = r"\\faceidentify-test.invalid\share"
    (tmp_path / "remote.png").symlink_to(share + r"\q.png")
    (tmp_path / "mounted").symlink_to(share, target_is_directory=True)
    real = tmp_path / "real"
    real.mkdir()
    api.image("q.png").replace(real / "q.png")
    link_directory(tmp_path / "pictures", real)

    for path in (tmp_path / "remote.png", tmp_path / "mounted" / "q.png"):
        refused = error(
            await api.client.post(FACE_SEARCH, json={"path": str(path)}),
            400,
            "QUERY_PATH_NOT_LOCAL",
        )
        assert str(path) not in str(refused)  # the path is not echoed back
    local = await api.client.post(FACE_SEARCH, json={"path": str(tmp_path / "pictures" / "q.png")})
    assert local.status_code == 200, local.text


async def test_device_names_and_unlisted_drives_are_refused_before_anything_is_opened(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #174: an extended path to NUL normalises to a device, and a drive that is not a
    local volume is refused. Any open or stat of such a target fails the test, so the refusal
    came first."""
    api = processing_api
    real_query = local_path._query_dos_device
    monkeypatch.setattr(
        local_path,
        "_query_dos_device",
        lambda drive: (
            "\\Device\\Mup\\faceidentify-test.invalid\\share"
            if drive == "Z:"
            else real_query(drive)
        ),
    )
    real_open = Path.open
    real_stat = os.stat

    def looks_remote(name: Any) -> bool:
        text = str(os.fspath(name)).upper()
        return text.startswith(("Z:", "\\\\")) or text.endswith(("NUL", "CON", "COM1", "COM1.TXT"))

    def guarded_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        assert not looks_remote(self), f"opened {self}"
        return real_open(self, *args, **kwargs)

    def guarded_stat(name: Any, *args: Any, **kwargs: Any) -> Any:
        assert not looks_remote(name), f"looked at {name}"
        return real_stat(name, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    monkeypatch.setattr(os, "stat", guarded_stat)

    for path in (r"\\?\C:\NUL", r"C:\CON", r"C:\COM1.txt", r"C:\a.png:stream", r"Z:\a.png"):
        refused = error(
            await api.client.post(FACE_SEARCH, json={"path": path}), 400, "QUERY_PATH_NOT_LOCAL"
        )
        assert path not in str(refused)


async def test_the_search_index_or_worker_being_unavailable_is_said_plainly(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    assert api.perception is not None
    assert api.backend.library is not None
    path = str(api.image("q.png"))

    def failed(_pixels: Any) -> Any:
        raise MLUnavailableError("the worker failed")

    monkeypatch.setattr(api.perception, "detect", failed)
    worker = await api.client.post(FACE_SEARCH, json={"path": path})
    monkeypatch.undo()

    def unusable(_space: Any) -> Any:
        raise IndexUnusableError("the index is damaged")

    monkeypatch.setattr(api.backend.library.coordinator, "open_for_recognition", unusable)
    index = await api.client.post(FACE_SEARCH, json={"path": path})

    assert error(worker, 503, "PERCEPTION_UNAVAILABLE")["retryable"] is True
    error(index, 503, "SEARCH_INDEX_UNAVAILABLE")


async def test_a_picture_of_several_faces_is_answered_face_by_face(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    assert api.perception is not None
    await name_identity(api, await face(api, "ada.png", 0), "Ada")
    await name_identity(api, await face(api, "bob.png", 1), "Bob")
    perception = api.perception
    boxes = [(0.1, 0.1, 0.4, 0.4), (0.5, 0.5, 0.9, 0.9)]

    def detect(_pixels: Any) -> Detected:
        return Detected(
            tuple(Detection(0, i, box, 0.9, None) for i, box in enumerate(boxes)),
            perception.detector,
        )

    def represent(_pixels: Any, _detections: Any) -> Represented:
        vectors = (FACES[0], FACES[1])
        return Represented(
            tuple(FaceVector(i, v, "L2_NORMALIZED") for i, v in enumerate(vectors)),
            perception.embedder,
            (),
        )

    monkeypatch.setattr(perception, "detect", detect)
    monkeypatch.setattr(perception, "represent", represent)

    found = await api.client.post(FACE_SEARCH, json={"path": str(api.image("two.png"))})

    first, second = found.json()["faces"]
    assert (first["index"], second["index"]) == (0, 1)
    assert first["possible_people"][0]["identity"]["person"]["display_name"] == "Ada"
    assert second["possible_people"][0]["identity"]["person"]["display_name"] == "Bob"
    assert second["bounding_box"]["x"] == 0.5


async def test_a_merged_person_is_offered_once_under_the_survivor(processing_api: Api) -> None:
    api = processing_api
    await name_identity(api, await face(api, "ada.png", 0), "Ada")
    await face(api, "other.png", 1)
    items = (await api.client.get("/api/v1/identities")).json()["items"]
    named = next(i for i in items if i["person"])
    other = next(i for i in items if not i["person"])
    merged = await api.client.post(
        "/api/v1/identities/merge",
        json={
            "identities": [
                {"id": named["id"], "revision": named["revision"]},
                {"id": other["id"], "revision": other["revision"]},
            ],
            "preferred_identity_id": named["id"],
        },
    )
    assert merged.status_code == 200, merged.text

    found = await look(api, FACES[1])

    people = found["faces"][0]["possible_people"]
    assert [p["identity"]["id"] for p in people].count(named["id"]) == 1
    assert other["id"] not in [p["identity"]["id"] for p in people]


async def test_searches_made_at_the_same_time_all_get_their_answer(processing_api: Api) -> None:
    api = processing_api
    await name_identity(api, await face(api, "ada.png", 0), "Ada")
    assert api.perception is not None
    api.perception.vector = FACES[0]
    path = str(api.image("q.png"))

    async with anyio.create_task_group() as group:
        answers: list[Any] = []

        async def ask_once() -> None:
            answers.append(await api.client.post(FACE_SEARCH, json={"path": path}))

        for _ in range(3):
            group.start_soon(ask_once)

    assert [a.status_code for a in answers] == [200] * 3
    assert len({a.text for a in answers}) == 1


async def test_too_many_searches_at_once_are_turned_away_and_the_slot_is_given_back(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    assert api.perception is not None
    api.perception.vector = FACES[0]
    path = str(api.image("q.png"))
    taken = threading.BoundedSemaphore(1)
    taken.acquire()
    monkeypatch.setattr(api.backend, "face_search_slots", taken)

    busy = await api.client.post(FACE_SEARCH, json={"path": path})
    taken.release()
    again = await api.client.post(FACE_SEARCH, json={"path": path})
    refused = await api.client.post(FACE_SEARCH, json={"path": str(api.folder / "nowhere.png")})
    after = await api.client.post(FACE_SEARCH, json={"path": path})

    assert error(busy, 429, "FACE_SEARCH_BUSY")["retryable"] is True
    assert again.status_code == 200
    assert refused.status_code == 400  # a refusal gives its slot back too
    assert after.status_code == 200


async def test_a_worker_output_lost_between_calls_is_a_retryable_503(
    processing_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = processing_api
    assert api.perception is not None

    def lost(_pixels: Any, _detections: Any) -> Any:
        raise ContractError(MLErrorCode.SHARED_MEMORY_UNAVAILABLE, "the output segment is gone")

    monkeypatch.setattr(api.perception, "represent", lost)

    response = await api.client.post(FACE_SEARCH, json={"path": str(api.image("q.png"))})

    assert error(response, 503, "PERCEPTION_UNAVAILABLE")["retryable"] is True


async def test_a_person_beyond_the_nearest_few_faces_is_still_offered(processing_api: Api) -> None:
    api = processing_api
    assert api.perception is not None
    await name_identity(api, await face(api, "x0.png", 0), "Xavier")
    for index in range(1, 7):  # seven faces of one person, all nearer than anyone else
        await face(api, f"x{index}.png", 0)
    api.perception.vector = FACES[1]
    await name_identity(api, await processed(api, "y.png"), "Yolanda")

    found = await look(api, FACES[0])

    names = [p["identity"]["person"]["display_name"] for p in found["faces"][0]["possible_people"]]
    assert names == ["Xavier", "Yolanda"]  # the processing shortlist (2 here) would stop at Xavier
