"""Sources over HTTP: import, list, detail and the original's media (M4 W3.2; TST-045).

A real application on a real temporary library: authenticated requests through the lifespan, files
on disk, the database behind it.
"""

import base64
import io
import secrets
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import anyio.to_thread
import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from backend.api.pagination import encode_cursor
from backend.api.routes import sources as source_routes
from backend.api.startup import Backend, MediaLimits, create_backend_app
from backend.app.sources.models import Artifact, ArtifactState, Source
from backend.infrastructure.media.video import MediaToolsMissingError
from tests.factories.models import ModelFactory
from tests.fixtures.api import MAX_BYTES, MAX_PIXELS, Api, error, imported, library_settings
from tests.fixtures.deterministic import FrozenClock, SeededUUIDs
from tests.fixtures.media import make_clip
from tests.fixtures.video_pipeline import painted_clip

# --- import ---------------------------------------------------------------------------------


async def test_a_managed_import_copies_the_image_into_the_library(api: Api) -> None:
    path = api.image("beach.png", size=(5, 4))

    source = await imported(api, path=str(path))

    assert source["type"] == "IMAGE"
    assert source["display_name"] == "beach"  # the file name without its extension
    assert source["availability"] == "AVAILABLE"
    assert source["processing_status"] == "NOT_PROCESSED"  # import is not processing
    assert source["storage_mode"] == "MANAGED"
    assert (source["width"], source["height"]) == (5, 4)
    assert source["mime_type"] == "image/png"
    assert source["thumbnail"] is None
    assert source["original"] == {
        "id": source["id"],
        "kind": "ORIGINAL",
        "url": f"/api/v1/sources/{source['id']}/media",
        "content_type": "image/png",
    }
    assert "path" not in str(source).lower().replace("storage_mode", "")  # no filesystem path
    assert str(path) not in str(source)
    path.unlink()  # the library no longer depends on the user's file
    media = await api.client.get(source["original"]["url"])
    assert media.status_code == 200


async def test_a_referenced_import_leaves_the_users_file_where_it_is(api: Api) -> None:
    path = api.image("holiday.jpg", fmt="JPEG")
    before = path.read_bytes()

    source = await imported(api, path=str(path), storage_mode="REFERENCED", display_name=" Trip ")

    assert source["storage_mode"] == "REFERENCED"
    assert source["display_name"] == "Trip"  # trimmed
    assert source["mime_type"] == "image/jpeg"
    assert path.read_bytes() == before  # never touched
    served = await api.client.get(source["original"]["url"])
    assert served.content == before  # served from where the user keeps it
    assert str(path) not in served.headers.get("content-disposition", "")


async def test_importing_the_same_file_twice_makes_two_sources(api: Api) -> None:
    path = api.image()

    first = await imported(api, path=str(path))
    second = await imported(api, path=str(path))

    assert first["id"] != second["id"]


async def test_an_original_is_copied_to_a_folder(api: Api, tmp_path: Path) -> None:
    path = api.image("holiday.png")
    source = await imported(api, path=str(path), display_name="Trip")
    url = f"/api/v1/sources/{source['id']}/export"
    out = tmp_path / "out"
    body = {"folder": str(out)}

    error(await api.client.post(url, json=body), 400, "EXPORT_FOLDER_INVALID")  # not there
    error(await api.client.post(url, json={"folder": "out"}), 422, "VALIDATION_ERROR")
    settings = api.backend.settings
    for ours in (
        settings.library_root,
        settings.library_root / "originals",
        settings.local_state_root,
    ):
        error(await api.client.post(url, json={"folder": str(ours)}), 400, "EXPORT_FOLDER_INVALID")

    out.mkdir()
    first = (await api.client.post(url, json=body)).json()
    again = (await api.client.post(url, json=body)).json()

    assert first == {"file_name": "holiday.png", "already_there": False}
    assert again == {"file_name": "holiday.png", "already_there": True}
    assert (out / "holiday.png").read_bytes() == path.read_bytes()
    missing = f"/api/v1/sources/{uuid.uuid4()}/export"
    error(await api.client.post(missing, json=body), 404, "SOURCE_NOT_FOUND")


async def test_an_export_that_fails_says_why(
    api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = await imported(api, path=str(api.image()), storage_mode="REFERENCED")
    url = f"/api/v1/sources/{source['id']}/export"
    body = {"folder": str(tmp_path)}

    def full(*_: Any, **__: Any) -> Any:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(source_routes, "export_copy", full)
        error(await api.client.post(url, json=body), 409, "EXPORT_FAILED")
    api.image().write_bytes(b"replaced")  # the referenced file is no longer what was imported
    error(await api.client.post(url, json=body), 404, "SOURCE_FILE_MISSING")


async def test_a_file_the_library_has_can_be_left_out(api: Api) -> None:
    url = "/api/v1/sources/import"
    path = api.image()
    renamed = api.folder / "renamed.png"
    renamed.write_bytes(path.read_bytes())
    again = {"path": str(renamed), "skip_existing": True}

    first = (await api.client.post(url, json={**again, "path": str(path)})).json()
    error(await api.client.post(url, json=again), 409, "SOURCE_ALREADY_IMPORTED")
    await api.client.post(f"/api/v1/sources/{first['id']}/recycle")
    error(await api.client.post(url, json=again), 409, "SOURCE_ALREADY_IMPORTED")

    other = api.image("other.png", size=(5, 4))
    assert (await api.client.post(url, json={**again, "path": str(other)})).status_code == 201
    error(
        await api.client.post(url, json={**again, "storage_mode": "REFERENCED"}),
        422,
        "VALIDATION_ERROR",
    )


async def test_import_failures_are_mapped_to_stable_codes(api: Api) -> None:
    post = api.client.post
    url = "/api/v1/sources/import"
    text = api.folder / "notes.txt"
    text.write_text("not an image")
    corrupt = api.folder / "broken.png"
    corrupt.write_bytes(api.image("good.png").read_bytes()[:40])
    big_pixels = api.image("wide.png", size=(MAX_PIXELS, 2))  # more pixels than allowed
    big_bytes = api.folder / "huge.png"
    big_bytes.write_bytes(b"\x89PNG" + b"0" * (MAX_BYTES + 1))

    error(
        await post(url, json={"path": str(api.folder / "absent.png")}),
        400,
        "SOURCE_FILE_UNREADABLE",
    )
    error(await post(url, json={"path": str(text)}), 415, "MEDIA_FORMAT_UNSUPPORTED")
    error(await post(url, json={"path": str(corrupt)}), 422, "MEDIA_CORRUPT")
    error(await post(url, json={"path": str(big_pixels)}), 413, "MEDIA_TOO_LARGE")
    error(await post(url, json={"path": str(big_bytes)}), 413, "SOURCE_FILE_TOO_LARGE")
    inside = api.backend.settings.library_root / "database" / "tiny.png"
    inside.write_bytes(b"x")  # small enough to reach the check that it is in the library
    error(
        await post(url, json={"path": str(inside), "storage_mode": "REFERENCED"}),
        400,
        "REFERENCED_FILE_INVALID",
    )
    named = await post(url, json={"path": str(api.image("n.png")), "display_name": "   "})
    detail = error(named, 422, "VALIDATION_ERROR")
    assert detail["details"]["fields"][0]["location"] == ["body", "display_name"]
    listing = (await api.client.get("/api/v1/sources")).json()
    assert [s["display_name"] for s in listing["items"]] == []  # nothing failed left a source


async def test_an_invalid_import_request_is_a_validation_error(api: Api) -> None:
    url = "/api/v1/sources/import"

    relative = error(
        await api.client.post(url, json={"path": "photo.png"}), 422, "VALIDATION_ERROR"
    )
    assert relative["details"]["fields"][0]["location"] == ["body", "path"]
    error(await api.client.post(url, json={}), 422, "VALIDATION_ERROR")
    error(
        await api.client.post(url, json={"path": str(api.image()), "storage_mode": "COPIED"}),
        422,
        "VALIDATION_ERROR",
    )


# --- list and detail ------------------------------------------------------------------------


async def test_the_list_pages_newest_first_without_repeats_or_gaps(api: Api) -> None:
    ids = [(await imported(api, path=str(api.image(f"p{n}.png"))))["id"] for n in range(5)]

    seen: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        body = (await api.client.get("/api/v1/sources", params=params)).json()
        seen += [item["id"] for item in body["items"]]
        assert set(body["items"][0]) == {
            "id", "type", "display_name", "availability", "processing_status", "thumbnail",
            "created_at", "updated_at",
        }  # fmt: skip
        if not body["page"]["has_more"]:
            assert body["page"]["next_cursor"] is None
            break
        cursor = body["page"]["next_cursor"]

    assert seen == sorted(ids, reverse=True)  # same instant: the unique id breaks ties, descending
    assert len(set(seen)) == 5


async def test_the_list_filters_by_state_and_refuses_bad_input(api: Api) -> None:
    await imported(api, path=str(api.image()))

    recycled = (await api.client.get("/api/v1/sources", params={"state": "RECYCLED"})).json()
    assert recycled["items"] == []
    assert recycled["page"]["has_more"] is False
    error(
        await api.client.get("/api/v1/sources", params={"state": "DELETED"}),
        422,
        "VALIDATION_ERROR",
    )
    error(await api.client.get("/api/v1/sources", params={"cursor": "junk"}), 400, "INVALID_CURSOR")
    # a cursor from another query is not accepted here
    other = (await api.client.get("/api/v1/sources", params={"limit": 1})).json()
    await imported(api, path=str(api.image("again.png")))
    wrong = (
        other["page"]["next_cursor"]
        or (
            (await api.client.get("/api/v1/sources", params={"limit": 1})).json()["page"][
                "next_cursor"
            ]
        )
    )
    error(
        await api.client.get("/api/v1/sources", params={"state": "RECYCLED", "cursor": wrong}),
        400,
        "INVALID_CURSOR",
    )


async def test_detail_reports_the_latest_processing_run(
    api: Api, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    source = await imported(api, path=str(api.image()))
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        build = ModelFactory(session, clock, new_id)
        earlier = clock() - timedelta(hours=1)
        build.run(source_id=uuid.UUID(source["id"]), state="FAILED", created_at=earlier)
        run = build.run(source_id=uuid.UUID(source["id"]), state="RUNNING")
        session.commit()
        run_id = run.id

    detail = (await api.client.get(f"/api/v1/sources/{source['id']}")).json()
    summary = (await api.client.get("/api/v1/sources")).json()["items"][0]

    assert detail["processing_status"] == "RUNNING" == summary["processing_status"]
    assert detail["latest_processing_run"] == {"id": str(run_id), "state": "RUNNING"}
    assert detail["state"] == "ACTIVE"
    assert detail["recycled_at"] is None


async def test_an_unknown_or_malformed_source_id(api: Api) -> None:
    missing = error(
        await api.client.get(f"/api/v1/sources/{uuid.UUID(int=99)}"), 404, "SOURCE_NOT_FOUND"
    )
    assert missing["details"] == {"source_id": str(uuid.UUID(int=99))}
    error(await api.client.get("/api/v1/sources/not-a-uuid"), 422, "VALIDATION_ERROR")
    error(
        await api.client.get(f"/api/v1/sources/{uuid.UUID(int=99)}/media"), 404, "SOURCE_NOT_FOUND"
    )


# --- media ----------------------------------------------------------------------------------


async def test_media_streams_the_original_with_a_content_type_and_an_etag(api: Api) -> None:
    path = api.image("photo.png")
    source = await imported(api, path=str(path))

    response = await api.client.get(f"/api/v1/sources/{source['id']}/media")

    assert response.status_code == 200
    assert response.content == path.read_bytes()
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "private, no-cache"
    etag = response.headers["etag"]
    assert etag.startswith('"')
    assert len(etag) == 66  # the SHA-256 in hex, quoted


async def test_media_answers_304_to_a_matching_etag_and_not_to_another(api: Api) -> None:
    source = await imported(api, path=str(api.image()))
    url = f"/api/v1/sources/{source['id']}/media"
    etag = (await api.client.get(url)).headers["etag"]

    same = await api.client.get(url, headers={"If-None-Match": etag})
    listed = await api.client.get(url, headers={"If-None-Match": f'"other", {etag}'})
    different = await api.client.get(url, headers={"If-None-Match": '"other"'})
    wildcard = await api.client.get(url, headers={"If-None-Match": "*"})
    weak = await api.client.get(url, headers={"If-None-Match": f"W/{etag}"})

    assert (same.status_code, same.content) == (304, b"")
    assert (wildcard.status_code, weak.status_code) == (304, 304)
    assert same.headers["etag"] == etag
    assert listed.status_code == 304
    assert different.status_code == 200


async def test_media_for_a_missing_original_is_a_stable_error(api: Api) -> None:
    managed = await imported(api, path=str(api.image("a.png")))
    referenced_path = api.image("b.png")
    referenced = await imported(api, path=str(referenced_path), storage_mode="REFERENCED")
    referenced_path.unlink()  # the user moved their file away
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:  # and recovery has marked one MISSING
        artifact = session.scalars(select(Artifact).where(Artifact.storage_key.is_not(None))).one()
        artifact.state = ArtifactState.MISSING
        assert artifact.storage_key is not None
        managed_path = api.backend.library.store.roots.path_for(artifact.storage_key)
        session.commit()
    managed_path.unlink()  # genuinely gone (opening a source verifies a missing original again)

    gone = error(await api.client.get(referenced["original"]["url"]), 404, "SOURCE_FILE_MISSING")
    flagged = error(
        await api.client.get(f"/api/v1/sources/{managed['id']}/media"), 404, "SOURCE_FILE_MISSING"
    )

    assert gone["details"] == {"availability": "MISSING"}
    assert flagged["details"] == {"availability": "MISSING"}
    detail = (await api.client.get(f"/api/v1/sources/{managed['id']}")).json()
    assert detail["availability"] == "MISSING"
    assert detail["original"] is None  # no media reference to bytes that are not there


async def test_a_well_formed_cursor_with_a_nonsense_key_is_invalid(api: Api) -> None:
    forged = encode_cursor("sources:ACTIVE", ["not-a-date", "not-an-id"])

    error(await api.client.get("/api/v1/sources", params={"cursor": forged}), 400, "INVALID_CURSOR")


async def test_media_is_missing_when_the_file_is_gone_even_if_the_row_still_says_available(
    api: Api,
) -> None:
    source = await imported(api, path=str(api.image()))
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        key = session.scalars(select(Artifact.storage_key)).one()
    assert key is not None
    api.backend.library.store.roots.path_for(key).unlink()  # lost behind the application's back

    gone = error(await api.client.get(source["original"]["url"]), 404, "SOURCE_FILE_MISSING")

    assert gone["details"] == {"availability": "MISSING"}


async def test_media_without_a_recorded_hash_has_no_etag_and_is_always_served(api: Api) -> None:
    path = api.image()
    source = await imported(api, path=str(path), storage_mode="REFERENCED")
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        session.scalars(select(Artifact)).one().sha256 = None
        session.commit()

    first = await api.client.get(source["original"]["url"])
    again = await api.client.get(source["original"]["url"], headers={"If-None-Match": '"any"'})

    assert first.content == again.content == path.read_bytes()
    assert "etag" not in first.headers


# --- access ---------------------------------------------------------------------------------


async def test_every_source_route_requires_the_launch_capability(api: Api) -> None:
    transport = httpx.ASGITransport(app=api.app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as anonymous:
        for method, path in (
            ("GET", "/api/v1/sources"),
            ("GET", f"/api/v1/sources/{uuid.UUID(int=1)}"),
            ("GET", f"/api/v1/sources/{uuid.UUID(int=1)}/media"),
            ("POST", "/api/v1/sources/import"),
        ):
            assert (await anonymous.request(method, path)).status_code == 401


async def test_the_source_routes_wait_for_the_library(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    app = create_backend_app(secret, library_settings(tmp_path, clock, new_id))
    # the application object without its lifespan: the library never opens
    app.state.backend = Backend(library_settings(tmp_path, clock, new_id))

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {secret}"}
    ) as client:
        body = (await client.get("/api/v1/sources")).json()["error"]

    assert body["code"] == "LIBRARY_UNAVAILABLE"
    assert body["retryable"] is True


async def test_import_is_unavailable_until_the_host_configures_its_limits(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    app = create_backend_app(secret, library_settings(tmp_path, clock, new_id))  # no limits
    async with app.router.lifespan_context(app):
        assert await anyio.to_thread.run_sync(app.state.backend.settled.wait, 60)
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
            headers={"Authorization": f"Bearer {secret}"},
        ) as client:
            response = await client.post("/api/v1/sources/import", json={"path": str(tmp_path)})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "IMPORT_UNAVAILABLE"


# --- videos (M6 step 3) ---------------------------------------------------------------------


async def test_a_video_is_imported_with_its_length(api: Api) -> None:
    path = make_clip(api.folder / "Party.mkv", seconds=1.5, encode=("-c:v", "mpeg4"))

    source = await imported(api, path=str(path))

    assert (source["type"], source["display_name"]) == ("VIDEO", "Party")
    assert (source["width"], source["height"]) == (160, 120)
    assert abs(source["duration_ms"] - 1500) <= 40  # Matroska rounds to its last frame
    assert source["mime_type"] == source["original"]["content_type"] == "video/x-matroska"
    assert source["processing_status"] == "NOT_PROCESSED"


async def test_video_import_failures_are_mapped_to_stable_codes(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "/api/v1/sources/import"
    picture = api.folder / "photo.avi"
    picture.write_bytes(api.image("p.png").read_bytes())
    damaged = api.folder / "cut.mp4"
    damaged.write_bytes(make_clip(api.folder / "whole.mp4").read_bytes()[:3000])

    error(await api.client.post(url, json={"path": str(picture)}), 415, "MEDIA_FORMAT_UNSUPPORTED")
    error(await api.client.post(url, json={"path": str(damaged)}), 422, "MEDIA_CORRUPT")

    def unavailable(_root: Path) -> None:
        raise MediaToolsMissingError("fixture unavailable")

    monkeypatch.setattr(source_routes, "media_tools", unavailable)
    unavailable_body = error(
        await api.client.post(url, json={"path": str(damaged)}), 503, "MEDIA_TOOLS_UNAVAILABLE"
    )
    assert "security software" in unavailable_body["message"]
    assert (await api.client.get("/api/v1/sources")).json()["items"] == []


async def video_with_face(
    api: Api, new_id: SeededUUIDs, *, at_ms: int = 1520, **fields: Any
) -> tuple[str, str]:
    """A clip whose green square (110 to 140, 70 to 100 of 160 x 120) appears after one second,
    and an observation of that square at `at_ms`. Returns the crop's address and the video's id."""
    source = await imported(api, path=str(painted_clip(api.folder / "squares.mp4")))
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        build = ModelFactory(session, api.clock, new_id)
        run = build.run(source_id=uuid.UUID(source["id"]))
        face = build.observation(run, **{
            "state": "ACTIVE", "frame_index": at_ms // 40, "timestamp_ms": at_ms,
            "bbox_x": 110 / 160, "bbox_y": 70 / 120, "bbox_width": 30 / 160,
            "bbox_height": 30 / 120, **fields,
        })  # fmt: skip
        session.commit()
        return f"/api/v1/sources/{source['id']}/faces/{face.id}/crop", source["id"]


async def test_a_video_face_is_cut_from_the_frame_it_was_seen_in(
    api: Api, new_id: SeededUUIDs
) -> None:
    url, _ = await video_with_face(api, new_id)

    response = await api.client.get(url)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "no-store"  # no copy of a face is left behind
    picture = Image.open(io.BytesIO(response.content)).convert("RGB")
    assert picture.size == (60, 60)  # the 30 pixel face with its margin
    red, green, blue = picture.getpixel((picture.width // 2, picture.height // 2))  # type: ignore[misc]
    assert green > 200
    assert max(red, blue) < 60


async def test_the_time_decides_what_the_video_face_shows(api: Api, new_id: SeededUUIDs) -> None:
    url, _ = await video_with_face(api, new_id, at_ms=520)  # (before the square appears)

    picture = Image.open(io.BytesIO((await api.client.get(url)).content)).convert("L")

    assert picture.getpixel((picture.width // 2, picture.height // 2)) < 40  # type: ignore[operator]


async def test_a_video_face_that_cannot_be_shown_is_not_found(
    api: Api, new_id: SeededUUIDs
) -> None:
    url, source_id = await video_with_face(api, new_id, at_ms=60_000)  # (after the video ends)
    error(await api.client.get(url), 404, "MEDIA_NOT_FOUND")
    base = f"/api/v1/sources/{source_id}/faces"
    error(await api.client.get(f"{base}/{uuid.uuid4()}/crop"), 404, "MEDIA_NOT_FOUND")


async def test_a_replaced_video_face_is_not_shown(api: Api, new_id: SeededUUIDs) -> None:
    url, _ = await video_with_face(api, new_id, state="SUPERSEDED")
    error(await api.client.get(url), 404, "MEDIA_NOT_FOUND")


async def test_a_video_face_says_why_it_cannot_be_read(
    api: Api, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    url, source_id = await video_with_face(api, new_id)
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        source = session.get_one(Source, uuid.UUID(source_id))
        key = session.get_one(Artifact, source.original_artifact_id).storage_key
    assert key is not None
    original = api.backend.library.store.roots.path_for(key)

    def unavailable(_root: Path) -> None:
        raise MediaToolsMissingError("fixture unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(source_routes, "media_tools", unavailable)
        error(await api.client.get(url), 503, "MEDIA_TOOLS_UNAVAILABLE")
    original.write_bytes(b"not a video")
    error(await api.client.get(url), 422, "MEDIA_CORRUPT")
    original.unlink()
    error(await api.client.get(url), 404, "MEDIA_NOT_FOUND")


async def image_with_face(
    api: Api, new_id: SeededUUIDs, *, turned: bool = False
) -> tuple[str, str]:
    """A 1600 x 1200 photograph, green where its face is (800 to 1200, 300 to 600) and red
    elsewhere. `turned`: stored on its side, with the camera's note to turn it back."""
    picture = Image.new("RGB", (1600, 1200), (220, 0, 0))
    picture.paste((0, 220, 0), (800, 300, 1200, 600))
    path, exif = api.folder / "photo.jpg", Image.Exif()
    if turned:
        picture, exif[0x0112] = picture.transpose(Image.Transpose.ROTATE_90), 6
    picture.save(path, quality=95, exif=exif)
    api.backend.media_limits = MediaLimits(max_pixels=1600 * 1200, max_bytes=100_000)
    source = await imported(api, path=str(path))
    assert (source["width"], source["height"]) == (1600, 1200)
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        build = ModelFactory(session, api.clock, new_id)
        face = build.observation(
            build.run(source_id=uuid.UUID(source["id"])),
            state="ACTIVE",
            bbox_x=0.5,
            bbox_y=0.25,
            bbox_width=0.25,
            bbox_height=0.25,
        )
        session.commit()
        return f"/api/v1/sources/{source['id']}", f"faces/{face.id}/crop"


def drawn(response: Any) -> Image.Image:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "no-store"  # no copy is left behind
    return Image.open(io.BytesIO(response.content)).convert("RGB")


@pytest.mark.parametrize("turned", [False, True])
async def test_a_picture_and_its_face_are_served_small_and_the_right_way_up(
    api: Api, new_id: SeededUUIDs, turned: bool
) -> None:
    base, crop = await image_with_face(api, new_id, turned=turned)

    whole = drawn(await api.client.get(f"{base}/preview"))
    face = drawn(await api.client.get(f"{base}/{crop}"))

    def green(picture: Image.Image, x: float, y: float) -> bool:
        r, g, _ = picture.getpixel((int(x * picture.width), int(y * picture.height)))  # type: ignore[misc]
        return bool(g > 150 and r < 80)

    assert whole.size == (640, 480)
    assert (green(whole, 0.6, 0.35), green(whole, 0.1, 0.35), green(whole, 0.6, 0.8)) == (
        True, False, False,
    )  # fmt: skip
    assert face.size in (
        (192, 144),
        (192, 145),
    )  # the 400 x 300 face with half as much again on every side
    assert green(face, 0.5, 0.5)
    assert not any(green(face, x, y) for x, y in ((0.1, 0.5), (0.9, 0.5), (0.5, 0.1), (0.5, 0.9)))


async def test_a_small_picture_is_never_made_larger(api: Api) -> None:
    path = api.folder / "small.png"
    Image.new("RGB", (120, 80), (10, 20, 30)).save(path)
    source = await imported(api, path=str(path))

    assert drawn(await api.client.get(f"/api/v1/sources/{source['id']}/preview")).size == (120, 80)


async def test_a_small_picture_says_why_it_cannot_be_made(api: Api, new_id: SeededUUIDs) -> None:
    base, crop = await image_with_face(api, new_id)
    source_id = uuid.UUID(base.rsplit("/", 1)[1])
    assert api.backend.library is not None
    assert api.backend.media_limits is not None
    with api.backend.library.session_factory() as session:
        artifact = session.get_one(
            Artifact, session.get_one(Source, source_id).original_artifact_id
        )
    assert artifact.storage_key is not None
    original = api.backend.library.store.roots.path_for(artifact.storage_key)

    for damaged in (b"not a picture", bytes(api.backend.media_limits.max_bytes + 1)):
        original.write_bytes(damaged)
        for path in ("preview", crop):
            error(await api.client.get(f"{base}/{path}"), 422, "MEDIA_CORRUPT")
    original.unlink()
    error(await api.client.get(f"{base}/preview"), 404, "SOURCE_FILE_MISSING")
    error(await api.client.get(f"{base}/{crop}"), 404, "MEDIA_NOT_FOUND")
    video, _ = await video_with_face(api, new_id)
    error(await api.client.get(f"{video.split('/faces/')[0]}/preview"), 404, "MEDIA_NOT_FOUND")


async def test_a_camera_is_not_served_by_the_source_routes(
    api: Api, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    """A camera has no original and is managed through the camera routes (M7 step 1): every
    Source route answers 404 for it, as for any id it does not serve, and changes nothing."""
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        camera = ModelFactory(session, clock, new_id).camera().source_id
        session.commit()
    base = f"/api/v1/sources/{camera}"
    for response in (
        await api.client.get(base),
        await api.client.get(f"{base}/media"),
        await api.client.get(f"{base}/preview"),
        await api.client.delete(base),
        await api.client.post(f"{base}/restore"),
        await api.client.post(f"{base}/recheck"),
        await api.client.post(f"{base}/relink", json={"path": str(api.image())}),
    ):
        error(response, 404, "SOURCE_NOT_FOUND")
    with api.backend.library.session_factory() as session:
        source = session.get(Source, camera)
        assert source is not None
        assert source.state == "ACTIVE"
