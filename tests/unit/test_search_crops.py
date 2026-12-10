import base64
import io
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from PIL import Image

from backend.app.recognition import search_crops as crop_module
from backend.app.recognition.search_crops import MAX_BASE64, search_crops


def face(index: int, x: float, y: float, width: float, height: float) -> SimpleNamespace:
    return SimpleNamespace(
        index=index, bounding_box=SimpleNamespace(x=x, y=y, width=width, height=height)
    )


def test_crops_use_full_resolution_and_preserve_edge_placement() -> None:
    pixels = np.zeros((100, 3000, 3), dtype=np.uint8)
    pixels[10:70, 0:40] = [250, 0, 0]
    crop = search_crops(pixels, [face(2, 0, 0.1, 40 / 3000, 0.6)])[0]
    assert crop["status"] == "available"
    assert crop["index"] == 2
    assert crop["placement"]["x"] > 0
    image = Image.open(io.BytesIO(base64.b64decode(crop["data_base64"])))
    assert image.width <= 50
    assert image.height <= 60
    assert image.getexif() == {}
    assert np.asarray(image)[30, 20, 0] > 200


def test_noisy_crops_are_bounded_and_later_faces_are_limited() -> None:
    pixels = np.random.default_rng(1).integers(0, 256, (800, 800, 3), dtype=np.uint8)
    crops = search_crops(pixels, [face(i, 0.1, 0.1, 0.8, 0.8) for i in range(34)])
    assert all(c["status"] == "available" for c in crops[:32])
    assert all(len(c["data_base64"]) <= MAX_BASE64 for c in crops[:32])
    assert [c["status"] for c in crops[32:]] == ["limit", "limit"]
    assert sum(len(c["data_base64"]) for c in crops[:32]) <= 1024 * 1024


def test_invalid_boxes_are_unavailable() -> None:
    pixels = np.zeros((30, 30, 3), dtype=np.uint8)
    crops = search_crops(
        pixels, [face(0, float("nan"), 0, 1, 1), face(1, 2, 2, 1, 1), face(2, 0, 0, 0, 1)]
    )
    assert [c["status"] for c in crops] == ["unavailable"] * 3


def test_all_image_edges_keep_crop_placement_inside_square() -> None:
    pixels = np.full((120, 120, 3), 127, dtype=np.uint8)
    faces = [
        face(0, 0, 0, 0.2, 0.5),
        face(1, 0.8, 0, 0.2, 0.5),
        face(2, 0, 0.8, 0.5, 0.2),
        face(3, 0.5, 0.8, 0.5, 0.2),
    ]
    for crop in search_crops(pixels, faces):
        assert crop["status"] == "available"
        box = crop["placement"]
        assert 0 <= box["x"] <= 1
        assert 0 <= box["y"] <= 1
        assert box["x"] + box["width"] <= 1
        assert box["y"] + box["height"] <= 1


def test_encoder_failure_does_not_fail_search(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise OSError("synthetic failure")

    monkeypatch.setattr(Image.Image, "save", fail)
    crop = search_crops(np.zeros((60, 60, 3), dtype=np.uint8), [face(0, 0, 0, 1, 1)])[0]
    assert crop == {"index": 0, "status": "unavailable"}


def test_crop_that_cannot_fit_after_all_retries_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(crop_module, "MAX_BASE64", 1)
    crop = search_crops(np.zeros((60, 60, 3), dtype=np.uint8), [face(0, 0, 0, 1, 1)])[0]
    assert crop == {"index": 0, "status": "unavailable"}


def test_size_fallback_reduces_quality_before_dimensions(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[tuple[tuple[int, int], int]] = []

    def save(image: Image.Image, output: Any, *, format: str, quality: int) -> None:
        attempts.append((image.size, quality))
        output.write(b"x" * (30_000 if len(attempts) <= 3 else 100))

    monkeypatch.setattr(Image.Image, "save", save)
    crop = search_crops(np.zeros((300, 300, 3), dtype=np.uint8), [face(0, 0, 0, 1, 1)])[0]
    assert crop["status"] == "available"
    assert attempts == [((256, 256), 85), ((256, 256), 70), ((256, 256), 55), ((192, 192), 85)]
