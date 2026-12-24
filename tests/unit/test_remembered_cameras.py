"""The list of this computer's cameras kept outside any library."""

import json
from pathlib import Path
from typing import Any

import pytest

from backend.app.cameras.remembered import FILE_NAME, RememberedCameras
from backend.infrastructure.media.camera import CaptureDevice

DOOR = CaptureDevice("Integrated Camera", "@door")
YARD = CaptureDevice("USB Camera", None)


def test_cameras_are_kept_one_for_each_device_and_forgotten(tmp_path: Path) -> None:
    cameras = RememberedCameras(tmp_path / "state")
    assert cameras.merge([]) == []
    cameras.add("Door", DOOR)
    cameras.add("Yard", YARD)
    cameras.add("Front door", DOOR)  # the same device again: its newest name
    again = RememberedCameras(tmp_path / "state")
    assert again.merge([]) == [("Yard", YARD), ("Front door", DOOR)]
    assert again.merge([("My door", DOOR)]) == [("Yard", YARD)]


def test_a_library_s_own_cameras_are_remembered_but_not_one_the_user_removed(
    tmp_path: Path,
) -> None:
    cameras = RememberedCameras(tmp_path)
    cameras.merge([("Door", DOOR)])
    assert cameras.merge([("Yard", YARD)]) == [("Door", DOOR)]  # another library, with its own
    cameras.forget(DOOR)
    assert cameras.merge([("Door", DOOR)]) == [("Yard", YARD)]  # still in the first library
    assert cameras.merge([]) == [("Yard", YARD)]
    cameras.add("Door", DOOR)  # added again on purpose
    assert cameras.merge([("Yard", YARD)]) == [("Door", DOOR)]


def test_known_cameras_are_given_even_when_the_list_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cameras = RememberedCameras(tmp_path)
    cameras.add("Door", DOOR)

    def locked(*_: Any) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr("backend.app.cameras.remembered.os.replace", locked)
    assert cameras.merge([("Yard", YARD)]) == [("Door", DOOR)]


@pytest.mark.parametrize(
    "text",
    [
        "{ not json",
        "[]",
        json.dumps({"cameras": [{"display_name": "Door"}]}),
        json.dumps({"cameras": [{"display_name": " ", "name": "x", "path": None}], "removed": []}),
        json.dumps({"cameras": [{"display_name": "Door", "name": "x", "path": 3}], "removed": []}),
    ],
)
def test_a_list_that_cannot_be_trusted_is_no_list(tmp_path: Path, text: str) -> None:
    (tmp_path / FILE_NAME).write_text(text, encoding="utf-8")
    assert RememberedCameras(tmp_path).merge([]) == []
