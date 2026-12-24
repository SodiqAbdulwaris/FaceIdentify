"""The camera routes over HTTP with a scripted camera (M7 step 5; API section 4 decision
2026-11-11; TST-071).

The application runs with processing on, painted perception (no model) and a planted frame source
(no camera): configure a camera, start a session, watch it run (status, preview), stop it, read
what it kept (unplaced faces and their crops), delete history, remove the camera.
"""

import base64
import dataclasses
import io
import sys
import threading
import time
import uuid
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import anyio
import numpy as np
import pytest
from PIL import Image
from sqlalchemy import func, select

from backend.api.routes import cameras as camera_routes
from backend.api.routes import face_search
from backend.api.startup import (
    MediaLimits,
    ProcessingUnavailableError,
    create_backend_app,
)
from backend.app.cameras.remembered import FILE_NAME, RememberedCameras
from backend.app.cameras.session import CameraSettings
from backend.app.memory.models import Observation
from backend.app.recognition.search_crops import search_crops
from backend.app.sources.models import Source
from backend.infrastructure.db.unit_of_work import DatabaseBusyError
from backend.infrastructure.media.camera import (
    CameraAccessDeniedError,
    CameraCannotOpenError,
    CameraError,
    CameraInUseError,
    CameraStalledError,
    CameraStreamError,
    CaptureDevice,
    LiveFrame,
)
from backend.infrastructure.media.video import MediaTools, MediaToolsMissingError
from tests.fixtures import api as api_fixtures
from tests.fixtures.api import (
    MAX_BYTES,
    MAX_PIXELS,
    Api,
    error,
    library_settings,
    processing_app,
    serving,
)
from tests.fixtures.camera_pipeline import PaintedCameraPerception, picture
from tests.fixtures.deterministic import FrozenClock, SeededUUIDs
from tests.integration.test_api_face_search import snapshot

DEADLINE = 20.0
TOKEN = base64.urlsafe_b64encode(bytes(32)).rstrip(b"=").decode("ascii")


class Planted:
    """A camera that shows `script` (pictures), then waits until it is stopped."""

    def __init__(
        self,
        script: list[Any],
        fail: CameraError | None = None,
        then: CameraError | None = None,
    ) -> None:
        """`fail`: refused at the start; `then`: raised once the script is shown."""
        self.script, self.fail, self.then = list(script), fail, then
        self.dropped = 0
        self.stopped = threading.Event()
        self.sequence = 0

    def start(self) -> None:
        if self.fail is not None:
            raise self.fail

    def latest(self, timeout: float) -> LiveFrame:
        if self.stopped.is_set():
            raise CameraStreamError("the capture was stopped")
        if self.script:
            self.sequence += 1
            return LiveFrame(self.sequence, self.sequence / 5, self.script.pop(0))
        if self.then is not None:
            raise self.then
        if self.stopped.wait(timeout):
            raise CameraStreamError("the capture was stopped")
        raise CameraStalledError("silent")

    def stop(self) -> None:
        self.stopped.set()


class Cameras:
    """What the planted cameras show, by device name."""

    def __init__(self) -> None:
        self.next: dict[str, Planted] = {}
        self.opened: list[str] = []

    def open(self, device: CaptureDevice, _settings: CameraSettings) -> Planted:
        self.opened.append(device.name)
        return self.next.pop(device.name, Planted([]))


@pytest.fixture
def cameras() -> Cameras:
    return Cameras()


@pytest.fixture
async def api(
    tmp_path: Path,
    clock: FrozenClock,
    new_id: SeededUUIDs,
    monkeypatch: pytest.MonkeyPatch,
    cameras: Cameras,
) -> AsyncIterator[Api]:
    async with processing_app(
        tmp_path, clock, new_id, monkeypatch,
        perceive=PaintedCameraPerception, open_camera=cameras.open,
    ) as running:  # fmt: skip
        yield running


async def eventually(check: Callable[[], Any]) -> Any:
    """Poll (the session runs on its own thread) until `check()` is truthy."""
    deadline = time.monotonic() + DEADLINE
    while not (value := await check()):
        assert time.monotonic() < deadline, "the condition never held"
        await anyio.sleep(0.02)
    return value


async def configure(api: Api, name: str = "Doorway", device: str = "Integrated Camera") -> str:
    response = await api.client.post(
        "/api/v1/cameras",
        json={"display_name": name, "device_name": device, "device_path": f"@{device}"},
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    assert body["session"]["state"] is None
    return str(body["id"])


async def status(api: Api, camera: str) -> dict[str, Any]:
    response = await api.client.get(f"/api/v1/cameras/{camera}/status")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_a_camera_is_configured_listed_and_read(api: Api) -> None:
    camera = await configure(api)

    listed = (await api.client.get("/api/v1/cameras")).json()
    assert [(c["id"], c["display_name"], c["device_path"]) for c in listed] == [
        (camera, "Doorway", "@Integrated Camera")
    ]
    one = (await api.client.get(f"/api/v1/cameras/{camera}")).json()
    assert one["device_name"] == "Integrated Camera"
    missing = uuid.uuid4()
    for response in (
        await api.client.get(f"/api/v1/cameras/{missing}"),
        await api.client.get(f"/api/v1/cameras/{missing}/status"),
        await api.client.post(f"/api/v1/cameras/{missing}/start"),
        await api.client.delete(f"/api/v1/cameras/{missing}"),
        await api.client.delete(f"/api/v1/cameras/{missing}", params={"history": "true"}),
        await api.client.post(f"/api/v1/cameras/{missing}/history/delete", json={}),
        await api.client.post(f"/api/v1/cameras/{missing}/stop"),
        await api.client.get(f"/api/v1/cameras/{missing}/preview"),
    ):
        error(response, 404, "CAMERA_NOT_FOUND")
    error(
        await api.client.post("/api/v1/cameras", json={"display_name": "", "device_name": "x"}),
        422,
        "VALIDATION_ERROR",
    )


async def test_a_session_runs_shows_a_preview_stops_and_keeps_its_faces(
    api: Api, cameras: Cameras
) -> None:
    camera = await configure(api)
    cameras.next["Integrated Camera"] = Planted([picture(("green", 20, 40))] * 5)

    started = await api.client.post(f"/api/v1/cameras/{camera}/start")
    assert started.status_code == 202, started.text
    assert started.json()["job_id"]
    running = await eventually(lambda: _when(status(api, camera), lambda s: s["frames"] == 5 and s))
    assert running["state"] == "RUNNING"
    assert running["open_encounters"] == 1
    preview = await api.client.get(f"/api/v1/cameras/{camera}/preview")
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/jpeg"
    assert preview.headers["cache-control"] == "no-store"
    assert preview.content[:2] == b"\xff\xd8"
    error(await api.client.post(f"/api/v1/cameras/{camera}/start"), 409, "CAMERA_BUSY")
    error(await api.client.delete(f"/api/v1/cameras/{camera}"), 409, "CAMERA_BUSY")
    error(
        await api.client.post(f"/api/v1/cameras/{camera}/history/delete", json={}),
        409,
        "CAMERA_BUSY",
    )

    stopped = await api.client.post(f"/api/v1/cameras/{camera}/stop")
    assert stopped.status_code == 202
    assert (stopped.json()["state"], stopped.json()["encounters"]) == ("STOPPED", 1)
    error(await api.client.get(f"/api/v1/cameras/{camera}/preview"), 404, "MEDIA_NOT_FOUND")
    faces = (await api.client.get(f"/api/v1/sources/{camera}/unresolved-faces")).json()["items"]
    assert faces  # the unknown face waits to be placed; no identity was made
    assert all(face["seen_at_ms"] is not None for face in faces)
    crop = await api.client.get(f"/api/v1/cameras/{camera}/faces/{faces[0]['observation_id']}/crop")
    assert crop.status_code == 200
    assert crop.content[:2] == b"\xff\xd8"
    error(
        await api.client.get(f"/api/v1/cameras/{camera}/faces/{uuid.uuid4()}/crop"),
        404,
        "MEDIA_NOT_FOUND",
    )
    assert (await api.client.post(f"/api/v1/cameras/{camera}/stop")).json()["state"] == "STOPPED"

    deleted = await api.client.post(f"/api/v1/cameras/{camera}/history/delete", json={})
    assert deleted.json() == {"faces": len(faces), "encounters": 0, "complete": True}
    assert (await api.client.get(f"/api/v1/sources/{camera}/unresolved-faces")).json()[
        "items"
    ] == []
    error(
        await api.client.post(
            f"/api/v1/cameras/{camera}/history/delete", json={"start_ms": 5, "end_ms": 4}
        ),
        422,
        "VALIDATION_ERROR",
    )


async def _now(value: Any) -> Any:
    return value


async def _when(awaitable: Any, test: Callable[[Any], Any]) -> Any:
    return test(await awaitable)


async def test_a_camera_face_placed_under_a_person_is_shown_by_its_kept_picture(
    api: Api, cameras: Cameras
) -> None:
    """A camera has no picture to cut a face from, so wherever the face is listed (a person's
    appearances) its brief says where its kept crop is."""
    camera = await configure(api)
    cameras.next["Integrated Camera"] = Planted([picture(("green", 20, 40))] * 5)
    await api.client.post(f"/api/v1/cameras/{camera}/start")
    await eventually(lambda: _when(status(api, camera), lambda s: s["frames"] == 5 and s))
    await api.client.post(f"/api/v1/cameras/{camera}/stop")
    [face, *_] = (await api.client.get(f"/api/v1/sources/{camera}/unresolved-faces")).json()[
        "items"
    ]

    placed = await api.client.post(
        f"/api/v1/representations/{face['representation_id']}/resolve", json={"identity_id": None}
    )
    assert placed.status_code == 200, placed.text
    identity = placed.json()["identity_id"]
    [appearance] = (await api.client.get(f"/api/v1/identities/{identity}/occurrences")).json()[
        "items"
    ]

    assert appearance["start_ms"] == face["seen_at_ms"]
    assert appearance["end_ms"] == face["seen_at_ms"]
    brief = appearance["representative_observation"]
    assert brief["source_id"] == camera
    assert brief["face_crop"]["kind"] == "FACE_CROP"
    assert brief["face_crop"]["url"] == f"/api/v1/cameras/{camera}/faces/{brief['id']}/crop"
    crop = await api.client.get(brief["face_crop"]["url"])
    assert (crop.status_code, crop.content[:2].hex()) == (200, "ffd8")  # a JPEG
    removed = await api.client.post(
        f"/api/v1/cameras/{camera}/history/delete",
        json={"start_ms": face["seen_at_ms"], "end_ms": face["seen_at_ms"]},
    )
    assert removed.status_code == 200
    assert (await api.client.get(brief["face_crop"]["url"])).status_code == 404


async def test_a_camera_that_shows_only_black_says_so(api: Api, cameras: Cameras) -> None:
    camera = await configure(api)
    shut = np.full((120, 160, 3), 4, dtype=np.uint8)  # as a real closed shutter gives
    lamp = shut.copy()
    lamp[:40, :40] = 60  # a dark room with something in it
    planted = cameras.next["Integrated Camera"] = Planted([shut] * 9)
    await api.client.post(f"/api/v1/cameras/{camera}/start")
    await eventually(lambda: _when(status(api, camera), lambda s: s["frames"] == 9 and s))
    assert (await status(api, camera))["dark"] is False  # not yet two seconds of it
    await api.client.post(f"/api/v1/cameras/{camera}/stop")

    planted = cameras.next["Integrated Camera"] = Planted([shut] * 10)
    await api.client.post(f"/api/v1/cameras/{camera}/start")
    dark = await eventually(lambda: _when(status(api, camera), lambda s: s["frames"] == 10 and s))
    assert (dark["state"], dark["dark"]) == ("RUNNING", True)
    planted.stop()
    await api.client.post(f"/api/v1/cameras/{camera}/stop")
    assert (await status(api, camera))["dark"] is False  # it is off, not dark

    cameras.next["Integrated Camera"] = Planted([*[shut] * 10, lamp])
    await api.client.post(f"/api/v1/cameras/{camera}/start")
    opened = await eventually(lambda: _when(status(api, camera), lambda s: s["frames"] == 11 and s))
    assert opened["dark"] is False  # the shutter was opened


async def test_a_search_that_meets_a_break_waits_for_the_next_picture(
    api: Api, cameras: Cameras
) -> None:
    class Woken(threading.Event):
        """Its first waiter is woken for a picture that a break has just taken away."""

        early = True

        def wait(self, timeout: float | None = None) -> bool:
            if self.early:
                self.early = False
                return True
            return super().wait(timeout)

    camera = await configure(api)
    cameras.next["Integrated Camera"] = Planted([small()], then=CameraStreamError("broke"))
    await api.client.post(f"/api/v1/cameras/{camera}/start")
    await eventually(lambda: _when(status(api, camera), lambda s: s["state"] == "RECONNECTING"))
    assert api.backend.cameras is not None
    session = api.backend.cameras._sessions[uuid.UUID(camera)]
    session.pictured = Woken()
    cameras.next["Integrated Camera"] = Planted([small()])  # it comes back

    found = await api.client.post(f"/api/v1/cameras/{camera}/search")

    assert found.status_code == 200, found.text
    assert session.pictured.early is False


async def test_a_break_in_the_stream_forgets_what_was_seen_before_it(
    api: Api, cameras: Cameras, monkeypatch: pytest.MonkeyPatch
) -> None:
    camera = await configure(api)
    planted = Planted([picture(("green", 20, 40))] * 10, then=CameraStreamError("broke"))
    cameras.next["Integrated Camera"] = planted
    await api.client.post(f"/api/v1/cameras/{camera}/start")
    broken = await eventually(
        lambda: _when(status(api, camera), lambda s: s["state"] == "RECONNECTING" and s)
    )

    assert broken["dark"] is False
    assert api.backend.cameras is not None
    session = api.backend.cameras._sessions[uuid.UUID(camera)]
    assert (session.last, session.boxes, session.dark_frames) == (None, [], 0)
    # a picture from before the break is not what the camera sees now
    error(await api.client.get(f"/api/v1/cameras/{camera}/preview"), 404, "MEDIA_NOT_FOUND")
    monkeypatch.setattr("backend.app.cameras.service.CAPTURE_SECONDS", 0.05)
    refused = await api.client.post(f"/api/v1/cameras/{camera}/search")
    assert refused.status_code >= 400


async def test_the_preview_shows_the_newest_picture_read_not_the_last_one_examined(
    api: Api, cameras: Cameras
) -> None:
    camera = await configure(api)
    planted = Planted([])  # nothing examined yet: the picture is shown all the same
    planted.view = np.full((120, 160, 3), 200, dtype=np.uint8)  # type: ignore[attr-defined]
    cameras.next["Integrated Camera"] = planted
    await api.client.post(f"/api/v1/cameras/{camera}/start")

    async def shown_now() -> Any:
        answer = await api.client.get(f"/api/v1/cameras/{camera}/preview")
        return answer if answer.status_code == 200 else None

    preview = await eventually(shown_now)
    shown = np.asarray(Image.open(io.BytesIO(preview.content)))
    assert shown.mean() > 190


async def test_a_camera_that_cannot_be_opened_ends_its_session_with_the_reason(
    api: Api, cameras: Cameras
) -> None:
    camera = await configure(api)
    cameras.next["Integrated Camera"] = Planted([], fail=CameraAccessDeniedError("refused"))

    assert (await api.client.post(f"/api/v1/cameras/{camera}/start")).status_code == 202
    ended = await eventually(
        lambda: _when(status(api, camera), lambda s: s["state"] == "FAILED" and s)
    )

    assert ended["failure_code"] == "CAMERA_ACCESS_DENIED"
    assert (await api.client.post(f"/api/v1/cameras/{camera}/stop")).json()["state"] == "FAILED"


async def test_removing_a_camera_keeps_its_history_unless_asked(api: Api, cameras: Cameras) -> None:
    kept, gone = await configure(api, "Hall"), await configure(api, "Gate", device="USB")

    assert (await api.client.delete(f"/api/v1/cameras/{kept}")).status_code == 204
    assert (
        await api.client.delete(f"/api/v1/cameras/{gone}", params={"history": "true"})
    ).status_code == 204

    assert (await api.client.get("/api/v1/cameras")).json() == []
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        states = dict(session.execute(select(Source.display_name, Source.state)).tuples().all())
    assert states["Hall"] == "UNAVAILABLE"  # its history is still in the library
    assert "Gate" not in states  # deleted for good: only a nameless tombstone is left
    error(await api.client.post(f"/api/v1/cameras/{kept}/start"), 404, "CAMERA_NOT_FOUND")


async def test_cameras_follow_the_user_to_another_library(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first library's cameras are in the next one, but not those removed; and a removed
    camera does not come back."""

    def run(library: str, folder: str, catalog: Any = None) -> Any:
        def settings(*args: Any) -> Any:
            (tmp_path / library).mkdir(exist_ok=True)
            return dataclasses.replace(library_settings(*args), library_root=tmp_path / library)

        monkeypatch.setattr(api_fixtures, "library_settings", settings)
        return processing_app(
            tmp_path, clock, new_id, monkeypatch, folder=folder, catalog=catalog,
            perceive=PaintedCameraPerception, open_camera=Cameras().open,
        )  # fmt: skip

    async def names(api: Api) -> list[str]:
        return [c["display_name"] for c in (await api.client.get("/api/v1/cameras")).json()]

    async with run("first", "a") as api:
        await configure(api, "Hall")
        gone = await configure(api, "Gate", device="USB")
        deleted = await configure(api, "Yard", device="Outdoor")
        await api.client.delete(f"/api/v1/cameras/{gone}")
        await api.client.delete(f"/api/v1/cameras/{deleted}", params={"history": "true"})
        first = api.catalog

    async with run("second", "b") as api:
        assert await names(api) == ["Hall"]
        (camera,) = (await api.client.get("/api/v1/cameras")).json()
        assert camera["device_path"] == "@Integrated Camera"
        assert camera["session"]["state"] is None  # nothing starts on its own
        await configure(api, "Shop", device="Till")

    async with run("first", "c", first) as api:
        assert await names(api) == ["Hall", "Shop"]


async def test_a_camera_list_made_before_this_feature_is_taken_from_the_library(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with processing_app(
        tmp_path, clock, new_id, monkeypatch, open_camera=Cameras().open
    ) as api:
        await configure(api, "Hall")
        catalog = api.catalog
    remembered = RememberedCameras(tmp_path / "local")
    (tmp_path / "local" / FILE_NAME).unlink()
    async with processing_app(
        tmp_path, clock, new_id, monkeypatch, folder="again", catalog=catalog,
        open_camera=Cameras().open,
    ):  # fmt: skip
        assert remembered.merge([]) == [
            ("Hall", CaptureDevice("Integrated Camera", "@Integrated Camera"))
        ]


@pytest.mark.parametrize("broken", ["_read", "_write"])
async def test_cameras_work_when_the_list_cannot_be_used(
    api: Api, monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    def refuse(*_: Any) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr(RememberedCameras, broken, refuse)
    assert api.backend.cameras is not None
    camera = await configure(api)
    api.backend.cameras.carry_over()
    assert (await api.client.delete(f"/api/v1/cameras/{camera}")).status_code == 204


async def test_a_busy_database_does_not_stop_the_start(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    def busy(*_: Any) -> None:
        raise DatabaseBusyError("locked")

    monkeypatch.setattr(RememberedCameras, "merge", busy)
    assert api.backend.cameras is not None
    api.backend.cameras.carry_over()  # logged, not raised


async def test_devices_are_listed_from_the_pinned_tool(
    api: Api, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        camera_routes, "list_devices", lambda _tools: [CaptureDevice("Integrated Camera", "@p")]
    )
    tools = _tools(tmp_path)
    monkeypatch.setattr(
        camera_routes, "media_tools", lambda _root: MediaTools(tools / "ffmpeg", tools / "ffprobe")
    )
    listed = (await api.client.get("/api/v1/cameras/devices")).json()
    assert listed == [{"name": "Integrated Camera", "path": "@p"}]

    def broken(_tools: Any) -> list[CaptureDevice]:
        raise CameraError("listing failed")

    monkeypatch.setattr(camera_routes, "list_devices", broken)
    error(await api.client.get("/api/v1/cameras/devices"), 503, "CAMERA_DISCONNECTED")

    def unavailable(_root: Path) -> None:
        raise MediaToolsMissingError("fixture unavailable")

    monkeypatch.setattr(camera_routes, "media_tools", unavailable)
    unavailable_body = error(
        await api.client.get("/api/v1/cameras/devices"), 503, "MEDIA_TOOLS_UNAVAILABLE"
    )
    assert "security software" in unavailable_body["message"]


def _tools(tmp_path: Path) -> Path:
    folder = tmp_path / "tools"
    folder.mkdir()
    for name in ("ffmpeg.exe", "ffprobe.exe", "ffmpeg", "ffprobe"):
        (folder / name).write_bytes(b"")
    return folder


async def test_without_processing_the_camera_routes_are_unavailable(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    app = create_backend_app(
        TOKEN,
        library_settings(tmp_path, clock, new_id),
        media_limits=MediaLimits(max_pixels=MAX_PIXELS, max_bytes=MAX_BYTES),
    )
    async with serving(app, TOKEN, tmp_path / "f", clock) as plain:
        error(await plain.client.get("/api/v1/cameras"), 503, "PROCESSING_UNAVAILABLE")


async def test_a_camera_that_breaks_is_reconnecting_until_it_comes_back(
    api: Api, cameras: Cameras
) -> None:
    camera = await configure(api)
    cameras.next["Integrated Camera"] = Planted(
        [picture()] * 2, then=CameraStreamError("unplugged")
    )
    error(await api.client.get(f"/api/v1/cameras/{camera}/preview"), 404, "MEDIA_NOT_FOUND")

    assert (await api.client.post(f"/api/v1/cameras/{camera}/start")).status_code == 202
    await eventually(lambda: _when(status(api, camera), lambda s: s["state"] == "RECONNECTING"))

    await eventually(lambda: _now(len(cameras.opened) == 2))  # it is opened again after a pause
    stopped = (await api.client.post(f"/api/v1/cameras/{camera}/stop")).json()
    assert stopped["state"] == "STOPPED"


async def test_a_session_that_crashes_is_failed_with_the_reason(api: Api, cameras: Cameras) -> None:
    camera = await configure(api)
    cameras.next["Integrated Camera"] = Planted([picture(("green", 20, 40))] * 2)
    assert api.perception is not None
    api.perception.fail_represent = RuntimeError("the worker went away")  # type: ignore[attr-defined]

    assert (await api.client.post(f"/api/v1/cameras/{camera}/start")).status_code == 202
    await eventually(lambda: _when(status(api, camera), lambda s: s["frames"] == 2))
    ended = (await api.client.post(f"/api/v1/cameras/{camera}/stop")).json()

    assert (ended["state"], ended["failure_code"]) == ("FAILED", "RuntimeError")


async def test_a_camera_and_its_history_are_not_deleted_while_it_runs(
    api: Api, cameras: Cameras
) -> None:
    camera = await configure(api)
    assert (await api.client.post(f"/api/v1/cameras/{camera}/start")).status_code == 202

    error(
        await api.client.delete(f"/api/v1/cameras/{camera}", params={"history": "true"}),
        409,
        "CAMERA_BUSY",
    )
    await api.client.post(f"/api/v1/cameras/{camera}/stop")


async def test_deletions_that_cannot_finish_yet_mark_recovery_degraded(
    api: Api, cameras: Cameras, monkeypatch: pytest.MonkeyPatch
) -> None:
    camera = await configure(api)
    cameras.next["Integrated Camera"] = Planted([picture(("green", 20, 40))] * 3)
    await api.client.post(f"/api/v1/cameras/{camera}/start")
    await eventually(lambda: _when(status(api, camera), lambda s: s["frames"] == 3))
    await api.client.post(f"/api/v1/cameras/{camera}/stop")
    assert api.backend.library is not None

    def locked(_key: str) -> None:
        raise PermissionError("the file is open")

    monkeypatch.setattr(api.backend.library.store, "delete", locked)
    deleted = (await api.client.post(f"/api/v1/cameras/{camera}/history/delete", json={})).json()
    assert deleted["complete"] is False
    assert api.backend.capabilities["recovery"] == "DEGRADED"

    api.backend.capabilities["recovery"] = "READY"
    other = await configure(api, "Gate", device="USB")
    cameras.next["USB"] = Planted([picture(("green", 20, 40))] * 3)
    await api.client.post(f"/api/v1/cameras/{other}/start")
    await eventually(lambda: _when(status(api, other), lambda s: s["frames"] == 3))
    await api.client.post(f"/api/v1/cameras/{other}/stop")
    gone = await api.client.delete(f"/api/v1/cameras/{other}", params={"history": "true"})
    assert gone.status_code == 202  # what is still owed is said, and finished at the next start
    assert gone.json()["state"] == "DELETING"
    assert gone.json()["outstanding"]
    assert api.backend.capabilities["recovery"] == "DEGRADED"


async def test_a_start_without_a_processing_configuration_is_unavailable(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    camera = await configure(api)
    assert api.backend.cameras is not None

    def unavailable(_session: Any) -> dict[str, Any]:
        raise ProcessingUnavailableError("no policy")

    monkeypatch.setattr(api.backend.cameras, "_request_for", unavailable)
    error(await api.client.post(f"/api/v1/cameras/{camera}/start"), 503, "PROCESSING_UNAVAILABLE")


@pytest.mark.skipif(sys.platform != "win32", reason="DirectShow and the pinned build")
async def test_the_real_capture_reports_a_missing_device(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No planted camera: the session opens the device through the pinned ffmpeg, which has no
    such device, and the session ends with that reason (no camera is used)."""
    async with processing_app(
        tmp_path, clock, new_id, monkeypatch, perceive=PaintedCameraPerception
    ) as real:
        camera = await configure(real, device="FaceIdentify Test Camera That Does Not Exist")
        assert (await real.client.post(f"/api/v1/cameras/{camera}/start")).status_code == 202
        ended = await eventually(
            lambda: _when(status(real, camera), lambda s: s["state"] == "FAILED" and s)
        )
        assert ended["failure_code"] == "CAMERA_DISCONNECTED"


# --- search with the camera (M7 step 6; spec 10.4; plan C10) -----------------------------------


def small() -> Any:
    """A green face on a picture within the test library's pixel limit (10,000)."""
    return picture(("green", 20, 40))[30:90, 0:80].copy()


async def test_a_face_in_front_of_the_camera_is_searched_and_nothing_is_kept(
    api: Api, cameras: Cameras
) -> None:
    camera = await configure(api)
    planted = Planted([small()])
    cameras.next["Integrated Camera"] = planted
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        before = session.scalar(select(func.count()).select_from(Observation))

    found = await api.client.post(f"/api/v1/cameras/{camera}/search")

    assert found.status_code == 200, found.text
    (face,) = found.json()["faces"]
    assert face["status"] in ("UNKNOWN", "POSSIBLE_PEOPLE")
    assert planted.stopped.is_set()  # the device was closed again at once
    with api.backend.library.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Observation)) == before
    assert api.perception is not None
    assert api.perception.classes[0] == "detect:INTERACTIVE"  # type: ignore[attr-defined]


async def test_camera_search_returns_opt_in_crop_without_saving_it(
    api: Api, cameras: Cameras, monkeypatch: pytest.MonkeyPatch
) -> None:
    camera = await configure(api)
    planted = Planted([small()])
    cameras.next["Integrated Camera"] = planted
    assert api.perception is not None
    detected = api.perception.detect
    crop = search_crops
    seen: dict[str, Any] = {}

    def detect_pixels(pixels: Any) -> Any:
        seen["detect"] = pixels.copy()
        return detected(pixels)

    def crop_pixels(pixels: Any, faces: Any) -> Any:
        seen["crop"] = pixels.copy()
        return crop(pixels, faces)

    monkeypatch.setattr(api.perception, "detect", detect_pixels)
    monkeypatch.setattr(face_search, "search_crops", crop_pixels)
    before = snapshot(api)
    found = await api.client.post(f"/api/v1/cameras/{camera}/search?include_crops=true")
    assert found.status_code == 200
    assert found.headers["cache-control"] == "no-store"
    assert found.json()["crops"][0]["status"] == "available"
    assert found.json()["crops"][0]["index"] == found.json()["faces"][0]["index"]
    assert planted.sequence == 1
    assert cameras.opened == ["Integrated Camera"]
    assert planted.stopped.is_set()
    assert np.array_equal(seen["detect"], seen["crop"])
    assert snapshot(api) == before


async def test_a_search_while_the_camera_runs_uses_its_newest_frame(
    api: Api, cameras: Cameras
) -> None:
    camera = await configure(api)
    cameras.next["Integrated Camera"] = Planted([small()] * 2)
    await api.client.post(f"/api/v1/cameras/{camera}/start")
    await eventually(lambda: _when(status(api, camera), lambda s: s["frames"] == 2))

    found = await api.client.post(f"/api/v1/cameras/{camera}/search")

    assert found.status_code == 200, found.text
    assert len(found.json()["faces"]) == 1
    assert cameras.opened == ["Integrated Camera"]  # not opened a second time
    await api.client.post(f"/api/v1/cameras/{camera}/stop")

    cameras.next["Integrated Camera"] = Planted([small()])
    again = await api.client.post(f"/api/v1/cameras/{camera}/search")  # (the session has ended)
    assert again.status_code == 200, again.text
    assert cameras.opened == ["Integrated Camera", "Integrated Camera"]


@pytest.mark.parametrize(
    ("failure", "status_code", "code"),
    [
        (CameraInUseError("busy"), 409, "CAMERA_IN_USE"),
        (CameraAccessDeniedError("refused"), 403, "CAMERA_ACCESS_DENIED"),
        (CameraCannotOpenError("no pin"), 503, "CAMERA_CANNOT_OPEN"),
        (CameraStalledError("silent"), 503, "CAMERA_DISCONNECTED"),
    ],
)
async def test_a_camera_that_gives_no_picture_is_reported(
    api: Api, cameras: Cameras, failure: CameraError, status_code: int, code: str
) -> None:
    camera = await configure(api)
    cameras.next["Integrated Camera"] = Planted([], fail=failure)

    error(await api.client.post(f"/api/v1/cameras/{camera}/search"), status_code, code)
    error(await api.client.post(f"/api/v1/cameras/{uuid.uuid4()}/search"), 404, "CAMERA_NOT_FOUND")


async def test_a_camera_search_waits_its_turn_with_the_other_searches(api: Api) -> None:
    camera = await configure(api)
    slots = api.backend.face_search_slots
    taken = 0
    while slots.acquire(blocking=False):
        taken += 1
    try:
        error(await api.client.post(f"/api/v1/cameras/{camera}/search"), 429, "FACE_SEARCH_BUSY")
    finally:
        for _ in range(taken):
            slots.release()


class Slow(Planted):
    """A camera whose first picture comes only when the test says so."""

    def __init__(self, script: list[Any]) -> None:
        super().__init__(script)
        self.go = threading.Event()

    def latest(self, timeout: float) -> LiveFrame:
        if not self.go.wait(timeout):
            raise CameraStalledError("silent")
        return super().latest(timeout)


async def test_a_search_just_after_start_waits_for_the_session_s_first_picture(
    api: Api, cameras: Cameras
) -> None:
    camera = await configure(api)
    slow = Slow([small()] * 2)
    cameras.next["Integrated Camera"] = slow
    await api.client.post(f"/api/v1/cameras/{camera}/start")

    async with anyio.create_task_group() as group:
        answers: list[Any] = []

        async def search() -> None:
            answers.append(await api.client.post(f"/api/v1/cameras/{camera}/search"))

        group.start_soon(search)
        await anyio.sleep(0.2)  # (the search is now waiting for the session's first picture)
        slow.go.set()

    assert answers[0].status_code == 200, answers[0].text
    assert cameras.opened == ["Integrated Camera"]  # the device was never opened twice
    await api.client.post(f"/api/v1/cameras/{camera}/stop")


async def test_a_session_that_gives_no_picture_fails_the_search_without_reopening(
    api: Api, cameras: Cameras, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.app.cameras import service as camera_service

    monkeypatch.setattr(camera_service, "CAPTURE_SECONDS", 0.2)
    camera = await configure(api)
    slow = Slow([small()])
    cameras.next["Integrated Camera"] = slow
    await api.client.post(f"/api/v1/cameras/{camera}/start")

    error(await api.client.post(f"/api/v1/cameras/{camera}/search"), 503, "CAMERA_DISCONNECTED")

    assert cameras.opened == ["Integrated Camera"]
    slow.go.set()
    await api.client.post(f"/api/v1/cameras/{camera}/stop")


class Waited(threading.Event):
    """An event that says when someone has started waiting for it."""

    def __init__(self) -> None:
        super().__init__()
        self.waiting = threading.Event()

    def wait(self, timeout: float | None = None) -> bool:
        self.waiting.set()
        return super().wait(timeout)


async def test_a_search_waiting_on_a_session_that_ends_opens_the_camera_itself(
    api: Api, cameras: Cameras
) -> None:
    camera = await configure(api)
    cameras.next["Integrated Camera"] = Slow([small()])  # the session never gets a picture
    await api.client.post(f"/api/v1/cameras/{camera}/start")
    assert api.backend.cameras is not None
    (running,) = api.backend.cameras._sessions.values()
    running.pictured = waited = Waited()

    async with anyio.create_task_group() as group:
        answers: list[Any] = []

        async def search() -> None:
            answers.append(await api.client.post(f"/api/v1/cameras/{camera}/search"))

        group.start_soon(search)
        # (no sleep: the search has entered its wait for the session's first picture)
        assert await anyio.to_thread.run_sync(waited.waiting.wait, DEADLINE)
        cameras.next["Integrated Camera"] = Planted([small()])
        await api.client.post(f"/api/v1/cameras/{camera}/stop")

    assert answers[0].status_code == 200, answers[0].text
    # (the session ended without a picture, so the device was free and the search opened it)
    assert cameras.opened == ["Integrated Camera", "Integrated Camera"]
