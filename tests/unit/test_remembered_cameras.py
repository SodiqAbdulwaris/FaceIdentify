"""The list of this computer's cameras kept outside any library."""

import json
from pathlib import Path

import pytest

from backend.app.cameras.remembered import FILE_NAME, RememberedCameras
from backend.infrastructure.media.camera import CaptureDevice

DOOR = CaptureDevice("Integrated Camera", "@door")
YARD = CaptureDevice("USB Camera", None)


def test_cameras_are_kept_one_for_each_device_and_forgotten(tmp_path: Path) -> None:
    cameras = RememberedCameras(tmp_path / "state")
    assert cameras.read() is None
    cameras.add("Door", DOOR)
    cameras.add("Yard", YARD)
    cameras.add("Front door", DOOR)  # the same device again: its newest name
    assert RememberedCameras(tmp_path / "state").read() == [("Yard", YARD), ("Front door", DOOR)]
    cameras.forget(DOOR)
    assert cameras.read() == [("Yard", YARD)]


@pytest.mark.parametrize(
    "text",
    [
        "{ not json",
        "[]",
        json.dumps({"cameras": [{"display_name": "Door"}]}),
        json.dumps({"cameras": [{"display_name": " ", "name": "x", "path": None}]}),
        json.dumps({"cameras": [{"display_name": "Door", "name": "x", "path": 3}]}),
    ],
)
def test_a_list_that_cannot_be_trusted_is_no_list(tmp_path: Path, text: str) -> None:
    (tmp_path / FILE_NAME).write_text(text, encoding="utf-8")
    assert RememberedCameras(tmp_path).read() is None
